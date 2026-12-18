import argparse
import concurrent.futures
import json
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_ENDPOINT = "http://127.0.0.1:8000/v1/messages"
DEFAULT_API_MODE = "anthropic"
DEFAULT_MODEL = "your-model-name"
DEFAULT_EXTRACT_MODE = "extract"
DEFAULT_QA_COUNT = 3
DEFAULT_BATCH_SIZE = 4
DEFAULT_MAX_BATCH_CHARS = 1800
DEFAULT_MAX_TOKENS_EXTRACT = 3072
DEFAULT_MAX_TOKENS_REWRITE = 4096
DEFAULT_TIMEOUT = 120
DEFAULT_WORKERS = 6
DEFAULT_DISABLE_THINKING = True
DEFAULT_RETRIES = 3

SYSTEM_PROMPT_EXTRACT = (
    '你是数据集构建专家。输入为JSON数组，每项含id、t(章节)、n(参考问答数)、s(带编号原句列表)。\n'
    '严格只输出合法JSON对象，必须使用英文双引号"，禁止中文引号作为JSON引号，格式示例：\n'
    '{"0":[["问题1",[0]],["问题2",[1,2]]]}\n'
    '规则：\n'
    '1.每项围绕n个左右生成不同角度、自包含且不重复的高质量问题(禁止用“上述/该段”等指代)；段落较长且要点丰富时可略多1~2个(最多不超过n+2个)；若内容信息量有限，宁缺毋滥，允许少于n个(纯过渡无实质内容可返回[])，严禁强行凑数或同义重复提问。\n'
    '2.答案必须只用s中的句编号数组表示(如[0,1])，绝不复写原文。\n'
    '3.禁止输出markdown代码块或任何多余文字。'
)

SYSTEM_PROMPT_REWRITE = (
    '你是数据集构建专家。输入为JSON数组，每项含id、t(章节)、n(参考问答数)、c(正文)。\n'
    '严格只输出合法JSON对象，必须使用英文双引号"，禁止中文引号作为JSON引号，格式示例：\n'
    '{"0":[["问题1","答案1"]]}\n'
    '规则：\n'
    '1.每项围绕n个左右生成不同角度、自包含且不重复的高质量问题(禁止用“上述/该段”等指代)；段落较长且要点丰富时可略多1~2个(最多不超过n+2个)；若内容信息量有限，宁缺毋滥，允许少于n个(纯过渡无实质内容可返回[])，严禁强行凑数或同义重复提问。\n'
    '2.答案忠实摘取/精简原文c，禁止编造，顺手修正明显OCR错字。\n'
    '3.禁止输出markdown代码块或任何多余文字。'
)


def split_sentences(text: str) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    parts = re.findall(r'[^。！？；\n]+(?:[。！？；]+[”’）\)》】」]*|\n+|$)', text)
    sents = [p.strip() for p in parts if p and p.strip()]
    return sents if sents else [text]


def _extract_source(row: dict) -> str:
    for field in ("dic", "dir_sim", "source", "book"):
        val = str(row.get(field, "") or "").strip()
        if val:
            return val
    return ""


def compact_title(row: dict) -> str:
    raw = str(row.get("dir_sim") or row.get("dic") or row.get("source") or "").strip()
    if not raw:
        return ""
    parts = [p.strip() for p in raw.split("#") if p.strip()]
    if len(parts) > 1:
        parts = parts[1:]
    return ">".join(parts[-2:])


def calc_target_count(content: str, qa_count: int = DEFAULT_QA_COUNT, adaptive: bool = True) -> int:
    qa_count = max(1, int(qa_count))
    if not adaptive:
        return qa_count
    length = len(content.strip())
    if length < 35:
        return 1
    if length < 75:
        return min(2, qa_count)
    return qa_count


def pack_batches(items: list[tuple[int, dict]], batch_size: int = DEFAULT_BATCH_SIZE, max_batch_chars: int = DEFAULT_MAX_BATCH_CHARS) -> list[list[tuple[int, dict]]]:
    batch_size = max(1, int(batch_size))
    max_batch_chars = max(200, int(max_batch_chars))
    batches = []
    cur = []
    cur_chars = 0
    for item in items:
        _, row = item
        c_len = len(str(row.get("content", "") or "").strip())
        if cur and (len(cur) >= batch_size or cur_chars + c_len > max_batch_chars):
            batches.append(cur)
            cur = []
            cur_chars = 0
        cur.append(item)
        cur_chars += c_len
    if cur:
        batches.append(cur)
    return batches


def _resolve_url(endpoint: str, api_mode: str) -> str:
    base = (endpoint or "").strip().rstrip("/")
    if not base:
        raise ValueError("接口地址不能为空")
    if api_mode == "anthropic":
        return base if base.endswith("/messages") else f"{base}/messages"
    return base if base.endswith("/chat/completions") else f"{base}/chat/completions"


def _strip_think_and_fences(text: str) -> str:
    cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL).strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    return cleaned


def _repair_json_quotes(s: str) -> str:
    s = re.sub(r'(?<=[\[\{,:])\s*[\u201c\u201d]', '"', s)
    s = re.sub(r'[\u201c\u201d](?=\s*[\]\},:])', '"', s)
    return s


def _loads_with_repair(raw: str):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return json.loads(_repair_json_quotes(raw))


def parse_batch_response(text: str, expected_ids: list[str]) -> dict[str, list]:
    cleaned = _strip_think_and_fences(text)
    try:
        parsed = _loads_with_repair(cleaned)
    except json.JSONDecodeError:
        obj_m = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if obj_m:
            parsed = _loads_with_repair(obj_m.group(0))
        elif len(expected_ids) == 1:
            arr_m = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
            if not arr_m:
                raise ValueError(f"模型未返回合法 JSON: {cleaned[:200]}")
            parsed = {expected_ids[0]: _loads_with_repair(arr_m.group(0))}
        else:
            raise ValueError(f"模型未返回合法 JSON 对象: {cleaned[:200]}")

    if isinstance(parsed, list) and len(expected_ids) == 1:
        parsed = {expected_ids[0]: parsed}
    if not isinstance(parsed, dict):
        raise ValueError(f"JSON 顶层不是对象: {type(parsed).__name__}")

    result = {}
    for k, v in parsed.items():
        if isinstance(v, list):
            result[str(k)] = v

    if len(expected_ids) == 1 and expected_ids[0] not in result:
        list_vals = [v for v in result.values() if isinstance(v, list)]
        if len(list_vals) == 1:
            result = {expected_ids[0]: list_vals[0]}
        else:
            raise ValueError(f"返回缺少目标 id={expected_ids[0]}: {list(result.keys())}")

    return result


def reconstruct_pairs(raw_pairs: list, sents: list[str], extract_mode: str, max_count: int = 0) -> list[dict]:
    out = []
    seen_q = set()
    for pair in raw_pairs:
        if isinstance(pair, dict):
            q = str(pair.get("question", pair.get("q", ""))).strip()
            ref = pair.get("answer", pair.get("a", pair.get("s", "")))
        elif isinstance(pair, (list, tuple)) and len(pair) >= 2:
            q = str(pair[0] or "").strip()
            ref = pair[1]
        else:
            continue

        if not q or q in seen_q:
            continue

        if extract_mode == "extract":
            if isinstance(ref, int):
                ref = [ref]
            if isinstance(ref, list):
                valid = []
                for x in ref:
                    try:
                        xi = int(x)
                        if 0 <= xi < len(sents):
                            valid.append(xi)
                    except (TypeError, ValueError):
                        continue
                if not valid:
                    continue
                valid = sorted(set(valid))
                a = "".join(sents[i] for i in valid).strip()
            elif isinstance(ref, str) and ref.strip():
                a = ref.strip()
            else:
                continue
        else:
            a = str(ref or "").strip()

        if q and a:
            seen_q.add(q)
            out.append({"question": q, "answer": a})
            if max_count > 0 and len(out) >= max_count:
                break
    return out


def call_llm_batch(
    batch_items: list[tuple[int, dict, list[str], int]],
    endpoint: str = DEFAULT_ENDPOINT,
    api_mode: str = DEFAULT_API_MODE,
    model: str = DEFAULT_MODEL,
    api_key: str = "",
    extract_mode: str = DEFAULT_EXTRACT_MODE,
    disable_thinking: bool = True,
    temperature: float = 0.2,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = DEFAULT_RETRIES,
) -> tuple[dict[str, list[dict]], dict]:
    url = _resolve_url(endpoint, api_mode)
    key = (api_key or "").strip()
    sys_prompt = SYSTEM_PROMPT_EXTRACT if extract_mode == "extract" else SYSTEM_PROMPT_REWRITE

    user_items = []
    sents_map = {}
    target_map = {}
    expected_ids = []
    for idx, row, sents, target_n in batch_items:
        sid = str(idx)
        expected_ids.append(sid)
        sents_map[sid] = sents
        c_len = len(str(row.get("content", "") or "").strip())
        target_map[sid] = target_n + 2 if c_len >= 400 else target_n + 1
        title = compact_title(row)
        if extract_mode == "extract":
            user_items.append({"id": sid, "t": title, "n": target_n, "s": [f"{i}:{s}" for i, s in enumerate(sents)]})
        else:
            user_items.append({"id": sid, "t": title, "n": target_n, "c": str(row.get("content", "") or "").strip()})

    user_text = json.dumps(user_items, ensure_ascii=False, separators=(",", ":"))
    max_tokens = DEFAULT_MAX_TOKENS_EXTRACT if (extract_mode == "extract" and disable_thinking) else DEFAULT_MAX_TOKENS_REWRITE
    if not disable_thinking:
        max_tokens = max(max_tokens, 6144)

    headers = {"Content-Type": "application/json"}
    if api_mode == "anthropic":
        headers["anthropic-version"] = "2023-06-01"
        if key:
            headers["x-api-key"] = key
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": [{"type": "text", "text": sys_prompt, "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user_text}],
        }
        if disable_thinking:
            payload["thinking"] = {"type": "disabled"}
    else:
        if key:
            headers["Authorization"] = f"Bearer {key}"
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_text},
            ],
        }

    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last_err = None
    total_usage = {"input_tokens": 0, "output_tokens": 0}

    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8")
            resp_json = json.loads(body)
            u = resp_json.get("usage") or {}
            total_usage["input_tokens"] += int(u.get("input_tokens") or u.get("prompt_tokens") or 0)
            total_usage["output_tokens"] += int(u.get("output_tokens") or u.get("completion_tokens") or 0)

            if api_mode == "anthropic":
                blocks = resp_json.get("content", [])
                text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")
            else:
                choices = resp_json.get("choices", [])
                if not choices:
                    raise ValueError(f"OpenAI 响应缺少 choices: {body[:200]}")
                text = choices[0].get("message", {}).get("content", "")

            parsed_map = parse_batch_response(text, expected_ids)
            reconstructed = {}
            for sid, raw_pairs in parsed_map.items():
                if sid in sents_map:
                    reconstructed[sid] = reconstruct_pairs(
                        raw_pairs, sents_map[sid], extract_mode, max_count=target_map.get(sid, 0)
                    )
            return reconstructed, total_usage
        except urllib.error.HTTPError as e:
            err_body = ""
            try:
                err_body = e.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            last_err = RuntimeError(f"HTTP {e.code}: {err_body}")
        except Exception as e:
            last_err = e

        if attempt < retries - 1:
            time.sleep(2 ** (attempt + 1))

    raise last_err


def _load_progress(progress_log: Path, legacy_json: Path) -> tuple[set[int], set[int]]:
    done_lines, failed_lines = set(), set()
    if legacy_json.exists():
        try:
            data = json.loads(legacy_json.read_text(encoding="utf-8"))
            done_lines.update(data.get("done_lines", []))
            failed_lines.update(data.get("failed_lines", []))
        except Exception:
            pass
    if progress_log.exists():
        with progress_log.open("r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s.startswith("D:"):
                    try:
                        idx = int(s[2:])
                        done_lines.add(idx)
                        failed_lines.discard(idx)
                    except ValueError:
                        pass
                elif s.startswith("F:"):
                    try:
                        idx = int(s[2:])
                        if idx not in done_lines:
                            failed_lines.add(idx)
                    except ValueError:
                        pass
    return done_lines, failed_lines


def run_conversion(
    input_path: str | Path,
    output_path: str | Path,
    endpoint: str = DEFAULT_ENDPOINT,
    api_mode: str = DEFAULT_API_MODE,
    model: str = DEFAULT_MODEL,
    api_key: str = "",
    extract_mode: str = DEFAULT_EXTRACT_MODE,
    qa_count: int = DEFAULT_QA_COUNT,
    adaptive: bool = True,
    batch_size: int = DEFAULT_BATCH_SIZE,
    max_batch_chars: int = DEFAULT_MAX_BATCH_CHARS,
    workers: int = DEFAULT_WORKERS,
    limit: int = 0,
    resume: bool = True,
    disable_thinking: bool = DEFAULT_DISABLE_THINKING,
    temperature: float = 0.2,
    stop_event: threading.Event | None = None,
    progress_callback=None,
) -> dict:
    in_file = Path(input_path)
    out_dir = Path(output_path)
    if out_dir.suffix.lower() == ".jsonl":
        out_dir = out_dir.with_suffix("")
    out_file = out_dir / "qa.jsonl"
    progress_log = out_dir / "progress.log"
    legacy_json = out_dir / "progress.json"
    failed_file = out_dir / "failed.jsonl"

    if not in_file.exists():
        raise FileNotFoundError(f"输入文件不存在: {in_file}")

    out_dir.mkdir(parents=True, exist_ok=True)

    if not resume:
        for p in (out_file, progress_log, legacy_json, failed_file):
            if p.exists():
                p.unlink()

    rows = []
    with in_file.open("r", encoding="utf-8") as f:
        for idx, raw_line in enumerate(f):
            line = raw_line.strip()
            if not line:
                continue
            row = json.loads(line)
            if not str(row.get("content", "") or "").strip():
                continue
            rows.append((idx, row))
            if limit > 0 and len(rows) >= limit:
                break

    total = len(rows)
    done_lines, failed_lines = _load_progress(progress_log, legacy_json) if resume else (set(), set())
    pending = [(idx, row) for idx, row in rows if idx not in done_lines]

    existing_qa_count = 0
    if resume and out_file.exists():
        with out_file.open("r", encoding="utf-8") as f:
            existing_qa_count = sum(1 for line in f if line.strip())

    start_time = time.time()
    stats = {
        "total": total,
        "processed": len([idx for idx, _ in rows if idx in done_lines]),
        "skipped": len([idx for idx, _ in rows if idx in done_lines]),
        "generated_qa": existing_qa_count,
        "failed": len([idx for idx, _ in rows if idx in failed_lines]),
        "requests": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "elapsed_sec": 0.0,
        "eta_sec": 0.0,
        "stopped": False,
        "output_dir": str(out_dir),
        "output_file": str(out_file),
    }

    if progress_callback:
        progress_callback(dict(stats), f"共读取 {total} 条，跳过已完成 {stats['skipped']} 条，待处理 {len(pending)} 条。")

    if not pending:
        return stats

    batches = pack_batches(pending, batch_size=batch_size, max_batch_chars=max_batch_chars)
    lock = threading.Lock()

    def process_batch(batch):
        if stop_event and stop_event.is_set():
            return [], {}, {}, {"input_tokens": 0, "output_tokens": 0}, 0, True

        prepared = []
        empty_ids = []
        for idx, row in batch:
            content = str(row.get("content", "") or "").strip()
            if not content:
                empty_ids.append(idx)
            else:
                sents = split_sentences(content)
                target_n = calc_target_count(content, qa_count=qa_count, adaptive=adaptive)
                prepared.append((idx, row, sents, target_n))

        results_by_idx = {idx: [] for idx in empty_ids}
        errors_by_idx = {}
        usage_sum = {"input_tokens": 0, "output_tokens": 0}
        req_count = 0

        if not prepared:
            return prepared, results_by_idx, errors_by_idx, usage_sum, req_count, False

        missing_items = []
        try:
            req_count += 1
            parsed_map, u = call_llm_batch(
                prepared,
                endpoint=endpoint,
                api_mode=api_mode,
                model=model,
                api_key=api_key,
                extract_mode=extract_mode,
                disable_thinking=disable_thinking,
                temperature=temperature,
            )
            usage_sum["input_tokens"] += u["input_tokens"]
            usage_sum["output_tokens"] += u["output_tokens"]
            for item in prepared:
                sid = str(item[0])
                c_len = len(str(item[1].get("content", "") or "").strip())
                if sid in parsed_map and (len(parsed_map[sid]) > 0 or c_len <= 20):
                    results_by_idx[item[0]] = parsed_map[sid]
                elif len(prepared) > 1:
                    missing_items.append(item)
                elif sid in parsed_map:
                    results_by_idx[item[0]] = parsed_map[sid]
                else:
                    errors_by_idx[item[0]] = f"模型返回缺少 id={sid}"
        except Exception as batch_err:
            if len(prepared) == 1:
                errors_by_idx[prepared[0][0]] = str(batch_err)
            else:
                missing_items = list(prepared)

        for item in missing_items:
            if stop_event and stop_event.is_set():
                return prepared, results_by_idx, errors_by_idx, usage_sum, req_count, True
            try:
                req_count += 1
                parsed_single, u = call_llm_batch(
                    [item],
                    endpoint=endpoint,
                    api_mode=api_mode,
                    model=model,
                    api_key=api_key,
                    extract_mode=extract_mode,
                    disable_thinking=disable_thinking,
                    temperature=temperature,
                )
                usage_sum["input_tokens"] += u["input_tokens"]
                usage_sum["output_tokens"] += u["output_tokens"]
                sid = str(item[0])
                if sid in parsed_single:
                    results_by_idx[item[0]] = parsed_single[sid]
                else:
                    errors_by_idx[item[0]] = f"单条重试仍缺少 id={sid}"
            except Exception as single_err:
                errors_by_idx[item[0]] = str(single_err)

        return prepared, results_by_idx, errors_by_idx, usage_sum, req_count, False

    with out_file.open("a", encoding="utf-8") as out_f, progress_log.open("a", encoding="utf-8") as prog_f:
        max_workers = max(1, int(workers))
        max_in_flight = max(max_workers * 3, 12)
        batch_iter = iter(enumerate(batches))
        in_flight = {}
        ready = {}
        next_to_commit = 0

        def submit_next(executor):
            if stop_event and stop_event.is_set():
                return False
            try:
                bno, b = next(batch_iter)
                fut = executor.submit(process_batch, b)
                in_flight[fut] = (bno, b)
                return True
            except StopIteration:
                return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            while len(in_flight) < max_in_flight and submit_next(executor):
                pass

            while in_flight:
                done_futs, _ = concurrent.futures.wait(
                    in_flight.keys(), return_when=concurrent.futures.FIRST_COMPLETED
                )
                for fut in done_futs:
                    bno, b = in_flight.pop(fut)
                    _, results_by_idx, errors_by_idx, usage_sum, req_count, was_stopped = fut.result()
                    if was_stopped:
                        stats["stopped"] = True
                    stats["requests"] += req_count
                    stats["input_tokens"] += usage_sum["input_tokens"]
                    stats["output_tokens"] += usage_sum["output_tokens"]
                    ready[bno] = (b, results_by_idx, errors_by_idx)

                while next_to_commit in ready:
                    c_batch, c_results, c_errors = ready.pop(next_to_commit)
                    batch_qa = 0
                    batch_ok = 0
                    batch_err = 0
                    first_q = ""

                    for idx, row in c_batch:
                        source = _extract_source(row)
                        if idx in c_results:
                            qa_list = c_results[idx]
                            for qa in qa_list:
                                record = {"question": qa["question"], "answer": qa["answer"], "source": source}
                                out_f.write(json.dumps(record, ensure_ascii=False) + "\n")
                                if not first_q:
                                    first_q = qa["question"]
                            prog_f.write(f"D:{idx}\n")
                            done_lines.add(idx)
                            failed_lines.discard(idx)
                            stats["processed"] += 1
                            batch_ok += 1
                            batch_qa += len(qa_list)
                        elif idx in c_errors:
                            with failed_file.open("a", encoding="utf-8") as fail_f:
                                fail_f.write(json.dumps({"line": idx + 1, "source": source, "error": c_errors[idx]}, ensure_ascii=False) + "\n")
                            prog_f.write(f"F:{idx}\n")
                            failed_lines.add(idx)
                            stats["failed"] += 1
                            batch_err += 1

                    out_f.flush()
                    prog_f.flush()

                    stats["generated_qa"] += batch_qa
                    elapsed = time.time() - start_time
                    stats["elapsed_sec"] = elapsed
                    done_this_run = stats["processed"] - stats["skipped"]
                    remain = max(0, total - stats["processed"])
                    stats["eta_sec"] = (elapsed / done_this_run * remain) if done_this_run > 0 else 0.0

                    if progress_callback:
                        err_note = f" | 失败:{batch_err}" if batch_err else ""
                        preview = first_q[:40] if first_q else "(无有效问答)"
                        msg = f"批次完成 {batch_ok} 条 -> +{batch_qa} QA{err_note} | {preview}"
                        progress_callback(dict(stats), msg)

                    next_to_commit += 1

                if not (stop_event and stop_event.is_set()):
                    while len(in_flight) < max_in_flight and submit_next(executor):
                        pass
                else:
                    stats["stopped"] = True

    stats["elapsed_sec"] = time.time() - start_time
    return stats


def _load_local_defaults() -> dict:
    from . import get_config_path
    cfg_path = get_config_path()
    if cfg_path.exists():
        try:
            return json.loads(cfg_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def main():
    local_cfg = _load_local_defaults()
    parser = argparse.ArgumentParser(description="将 JSONL 批量转换为问答对")
    parser.add_argument("--input", required=True, help="输入 JSONL/TXT 文件路径")
    parser.add_argument("--output", default="", help="输出目录路径（默认同目录 <文件名>_qa 文件夹）")
    parser.add_argument("--endpoint", default=local_cfg.get("endpoint") or DEFAULT_ENDPOINT, help="模型接口地址")
    parser.add_argument("--api-mode", default=local_cfg.get("api_mode") or DEFAULT_API_MODE, choices=["anthropic", "openai"], help="接口协议")
    parser.add_argument("--model", default=local_cfg.get("model") or DEFAULT_MODEL, help="模型名称")
    parser.add_argument("--api-key", default=local_cfg.get("api_key") or "", help="API Key（本地免 Key 可留空）")
    parser.add_argument("--mode", default=DEFAULT_EXTRACT_MODE, choices=["extract", "rewrite"], help="extract=原文抽取, rewrite=模型改写")
    parser.add_argument("--qa-count", type=int, default=DEFAULT_QA_COUNT, help="每条参考问答数（默认围绕该数量生成，长段可略多1~2条）")
    parser.add_argument("--no-adaptive", action="store_true", help="关闭短段自动降档")
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="单次请求打包条数")
    parser.add_argument("--max-batch-chars", type=int, default=DEFAULT_MAX_BATCH_CHARS, help="单批最大字符数")
    parser.add_argument("--workers", type=int, default=DEFAULT_WORKERS, help="并发线程数")
    parser.add_argument("--limit", type=int, default=0, help="仅处理前 N 个 content（0=全部）")
    parser.add_argument("--enable-thinking", action="store_true", help="开启思考链")
    parser.add_argument("--temperature", type=float, default=0.2, help="采样温度")
    parser.add_argument("--reset", action="store_true", help="忽略断点进度从头开始")
    args = parser.parse_args()

    in_path = Path(args.input)
    out_path = Path(args.output) if args.output else in_path.with_name(f"{in_path.stem}_qa")

    def on_progress(stats, msg):
        print(
            f"[{stats['processed']}/{stats['total']} | QA:{stats['generated_qa']} | Req:{stats['requests']} "
            f"| Tok:{stats['input_tokens']}+{stats['output_tokens']} | 失败:{stats['failed']}] {msg}",
            flush=True,
        )

    res = run_conversion(
        input_path=in_path,
        output_path=out_path,
        endpoint=args.endpoint,
        api_mode=args.api_mode,
        model=args.model,
        api_key=args.api_key,
        extract_mode=args.mode,
        qa_count=args.qa_count,
        adaptive=not args.no_adaptive,
        batch_size=args.batch_size,
        max_batch_chars=args.max_batch_chars,
        workers=args.workers,
        limit=args.limit,
        resume=not args.reset,
        disable_thinking=not args.enable_thinking,
        temperature=args.temperature,
        progress_callback=on_progress,
    )
    print(f"\n完成！输出目录：{res['output_dir']}（问答文件：{res['output_file']}）")
    print(
        f"总计：{res['total']} 条 | 成功：{res['processed']} 条 | 生成问答：{res['generated_qa']} 条 | "
        f"请求数：{res['requests']} 次 | Token：入 {res['input_tokens']} / 出 {res['output_tokens']} | "
        f"耗时：{res['elapsed_sec']:.1f}s | 失败：{res['failed']} 条"
    )


if __name__ == "__main__":
    main()