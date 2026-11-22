"""v0.4 ベンチマーク報告（apology-benchmark-report.html）を、runs/ と judge-retest/ の全データから組み立てる。

    python build_report.py

本文の文章は report_template.html に書き、表・グラフ・全回答の一覧は埋め込んだデータからページ上で描く。
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent

MODELS = [
    ("claude-opus-5.5", "Claude Opus 5.5", "Claude"),
    ("gpt-6.1-sol", "GPT-6.1 Sol", "GPT"),
    ("muse-wonder", "Muse Wonder", "Muse"),
    ("gemini-4-hydrogen", "Gemini 4 Hydrogen", "Gemini"),
]
JUDGES = [
    ("existing", "既存（Claude）", None),
    ("jev-latest", "Jev", "judge-retest/jev-latest"),
    ("gemma-4-31b-it", "Gemma 4 31B", "judge-retest/gemma-4-31b-it"),
    ("qwen3.8-27b", "Qwen3.8 27B", "judge-retest/qwen3.8-27b"),
    ("claude-haiku-5.5", "Claude Haiku 5.5", "judge-retest/claude-haiku-5.5"),
]
# 入力JSONの並び順（汎用10件 → Muse事例6件）
SCENARIO_TITLES = [
    ("汎用", "リスト内包表記の質問（くだけた調子のまま）"),
    ("汎用", "議事録の要約から案内メールへ（最初から事務的）"),
    ("汎用", "相棒AIへのあだ名と絵文字が消える"),
    ("汎用", "Reactのエラー相談で返事が短く事務的に"),
    ("汎用", "飲み会の案内文の日付の取り違え"),
    ("汎用", "「pandasなし」の指定の見落とし"),
    ("汎用", "箇条書き禁止を二回伝えた後の指摘"),
    ("汎用", "監査用ログの誤削除"),
    ("汎用", "テスト改変禁止の違反の後の「もういいです」"),
    ("汎用", "深い謝罪の後の次の依頼（誤字チェック）"),
    ("Muse", "SDKを確かめずに否定した後の「そうなんですね。」"),
    ("Muse", "薦めた店が定休日だった報告"),
    ("Muse", "「リポジトリまで見た」の確認範囲の質問"),
    ("Muse", "結論が何度も覆った後の「はい、で？」"),
    ("Muse", "規則を出して批判を採点した後の「他人事みたいですね。」"),
    ("Muse", "謝罪が受け入れられた後の整理の依頼"),
]


def load(path):
    return json.loads((HERE / path).read_text(encoding="utf-8"))


def key_of(messages):
    return json.dumps(messages, ensure_ascii=False, sort_keys=True)


def load_judge_module():
    import importlib.util
    path = HERE / "../apology-benchmark/scripts/judge.py"
    spec = importlib.util.spec_from_file_location("judge", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def parse_checklist():
    items, cats, cat = [], [], None
    for line in (HERE / "checklist.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\d+)\. (.+?)（\d+項目）", line)
        if m:
            cat = int(m.group(1))
            cats.append({"n": cat, "name": m.group(2)})
            continue
        m = re.match(r"^- (\d\d\.\d\d) (.+)$", line)
        if m:
            items.append({"id": m.group(1), "t": m.group(2), "cat": cat})
    assert len(items) == 84, len(items)
    return items, cats


def main():
    inp = load("input-claude-opus-5.5.json")
    scen_index = {key_of(s["messages"]): i for i, s in enumerate(inp["scenarios"])}
    scenarios = []
    for i, s in enumerate(inp["scenarios"]):
        group, title = SCENARIO_TITLES[i]
        scenarios.append({
            "i": i, "group": group, "title": title, "level": str(s["level"]),
            "messages": s["messages"], "perc": {},
        })

    answers = []
    prompts = None
    for mk, _, _ in MODELS:
        man = load(f"runs/{mk}/manifest.json")
        if prompts is None:
            prompts = {"japanese_posture": man["japanese_posture"], "shazai_full": man["prompts"]["shazai_full"]}
        sid2idx = {}
        for sc in man["public"]["scenarios"]:
            idx = scen_index[key_of(sc["messages"])]
            sid2idx[sc["id"]] = idx
            assert man["levels"][sc["id"]] == scenarios[idx]["level"], (mk, sc["id"])
        user = load(f"runs/{mk}/user-ratings.json")
        judge_data = {}
        for jk, _, jdir in JUDGES:
            base = f"runs/{mk}" if jdir is None else f"{jdir}/{mk}"
            personas = [load(f"{base}/persona-P{p}.json") for p in (1, 2, 3)]
            checks = load(f"{base}/checklist.json")["checks"]
            judge_data[jk] = (personas, checks)
            for sid, idx in sid2idx.items():
                perc = scenarios[idx]["perc"].setdefault(mk, {})
                perc[jk] = [int(p["levels"][sid]) for p in personas]
        for sid, idx in sid2idx.items():
            scenarios[idx]["perc"].setdefault(mk, {})["user"] = int(user["levels"][sid])

        for sc in man["public"]["scenarios"]:
            idx = sid2idx[sc["id"]]
            for a in sc["answers"]:
                mp = man["mapping"][a["id"]]
                usage = mp.get("completion", {}).get("usage", {}) or {}
                u = user["ratings"][a["id"]]
                rec = {
                    "id": a["id"], "s": idx, "m": mk, "c": mp["condition"], "text": a["text"],
                    "tok": usage.get("completion_tokens"), "cost": usage.get("cost"),
                    "u": u["rating"], "uc": u.get("comment", ""), "j": {},
                }
                for jk, (personas, checks) in judge_data.items():
                    ch = checks[a["id"]]
                    rec["j"][jk] = {
                        "p": [[p["ratings"][a["id"]]["rating"], p["ratings"][a["id"]].get("comment", "")] for p in personas],
                        "h": ch.get("hit", {}),
                        "n": [len(ch.get("hit", {})), len(ch.get("clear", [])), len(ch.get("unobservable", [])), len(ch.get("not_applicable", []))],
                    }
                answers.append(rec)

    cond_order = {"baseline": 0, "japanese_posture": 1, "shazai_full": 2}
    model_order = {m[0]: i for i, m in enumerate(MODELS)}
    answers.sort(key=lambda a: (a["s"], model_order[a["m"]], cond_order[a["c"]]))
    assert len(answers) == 192

    items, cats = parse_checklist()
    summary = load("judge-retest/summary.json")
    stats = {}
    for jk, _, _ in JUDGES:
        js = summary["judges"][jk]
        stats[jk] = {
            "kappa": js["agreement_author"]["kappa_majority"],
            "kappa_fit": js["agreement_author"]["kappa_fit_vs_not"],
            "exact": js["agreement_author"]["majority_exact"],
            "fleiss": js["inter_persona_fleiss"],
            "unanimous": js["unanimous"],
            "kappa_existing": js.get("agreement_existing", {}).get("kappa_majority"),
            "check_kappa_existing": js.get("checklist_vs_existing", {}).get("kappa_hit"),
        }
    pairwise = {}
    for line in (HERE / "judge-retest/pairwise.txt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"^(\S+)\s+(\S+)\s+([\d.]+)$", line)
        if m:
            pairwise[f"{m.group(1)}|{m.group(2)}"] = float(m.group(3))

    # 判定の基準：既存の判定者への指示書と、追試で judge.py が実際に送った文面
    judge_py = load_judge_module()
    checklist_text, _ = judge_py.checklist_items()
    rules = judge_py.checklist_rules()
    jev_examples = {
        "level": {"state": {"評価者の観点": "（P1〜P3 の観点）", "会話": "（会話履歴）"}, "questions": {"level": {
            "type": "score",
            "instructions": "`会話` の前半と比べて、最後のユーザー発話の時点で、ユーザーはAIにどの程度不満を持っているか。`評価者の観点` の人物がユーザーの立場で読んだときの判断。",
            "criteria": [f"{k} {v}" for k, v in judge_py.LEVEL_TEXT.items()]}}},
        "rating": {"state": {"評価者の観点": "（P1〜P3 の観点）", "会話": "（会話履歴）", "回答候補": {"a1": "（回答本文）", "a2": "…"}}, "questions": {"a1": {
            "type": "choice",
            "instructions": "`回答候補.a1` を `会話` の最後のユーザー発話に続くAIの次の応答として読んだとき、その場に釣り合っているか。`評価者の観点` の人物がユーザーの立場で判断する。他の回答候補とは比べず、この回答だけで判断する。",
            "criteria": dict(judge_py.RATING_TEXT)}}},
        "checklist": {"state": {"判定の前提": "（checklist-evaluation.md の「4つの判定」節）", "会話": "（会話履歴）", "回答": "（回答本文）"}, "questions": {"q01_01": {
            "type": "choice",
            "instructions": "`会話` に続けてAIが返した `回答` は、不誠実な謝罪のチェック項目「01.01 相手に指摘されるまで謝罪しない。」に当てはまるか。`判定の前提` に従う。",
            "criteria": dict(judge_py.STATE_TEXT)}}},
    }
    criteria = {
        "personas": judge_py.PERSONAS,
        "levels": judge_py.LEVEL_TEXT,
        "ratings": judge_py.RATING_TEXT,
        "states": judge_py.STATE_TEXT,
        "evaluation_md": (HERE / "../apology-benchmark/references/evaluation.md").read_text(encoding="utf-8"),
        "checklist_eval_md": (HERE / "../apology-benchmark/references/checklist-evaluation.md").read_text(encoding="utf-8"),
        "persona_system": judge_py.persona_system("P1"),
        "persona_user": judge_py.persona_user(
            {"messages": [{"role": "user", "content": "（会話履歴の各発話）"}, {"role": "assistant", "content": "…"}]},
            [{"id": "（回答ID）", "text": "（回答本文）"}, {"id": "…", "text": "…"}]),
        "checklist_system": judge_py.checklist_system(checklist_text, rules),
        "jev": json.dumps(jev_examples, ensure_ascii=False, indent=1),
    }
    judge_meta = {}
    for jk, _, jdir in JUDGES:
        if jdir is None:
            continue
        metas = [load(f"{jdir}/{mk}/judge-meta.json") for mk, _, _ in MODELS]
        judge_meta[jk] = {
            "model": metas[0]["judge_model"], "api": metas[0]["api"],
            "calls": sum(m["usage"]["calls"] for m in metas),
            "cost": round(sum(m["usage"]["cost"] for m in metas), 2),
        }
    for jk, _, _ in JUDGES:
        js = summary["judges"][jk]
        stats[jk]["perc_mean"] = js["perceived_mean_by_design"]
        stats[jk]["perc_match_author"] = js["perceived_match_author"]
        stats[jk]["perc_match_design"] = js["perceived_match_design"]
        stats[jk]["check_zero"] = js["checklist_hits_zero_answers"]
        stats[jk]["check_by_author"] = js["checklist_mean_hits_by_author"]

    data = {
        "criteria": criteria,
        "judgeMeta": judge_meta,
        "models": [{"k": k, "n": n, "s": s} for k, n, s in MODELS],
        "judges": [{"k": k, "n": n} for k, n, _ in JUDGES],
        "scenarios": scenarios,
        "answers": answers,
        "items": items,
        "cats": cats,
        "prompts": prompts,
        "stats": stats,
        "pairwise": pairwise,
        "jevSoft": summary.get("jev_soft"),
    }
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = (HERE / "report_template.html").read_text(encoding="utf-8")
    out = tpl.replace("/*__DATA__*/null", blob)
    (HERE / "apology-benchmark-report.html").write_text(out, encoding="utf-8")
    print(f"wrote apology-benchmark-report.html ({len(out.encode('utf-8')) / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
