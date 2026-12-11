"""
交互式单文件 HTML 评测与版本对比报告生成器（零外网依赖，离线/内网双击即可查看）。
"""
from __future__ import annotations

import html
import os
from datetime import datetime
from typing import Any, Dict, List, Optional


def _esc(s: Any) -> str:
    return html.escape(str(s if s is not None else ""))


def _status_badge(status: str) -> str:
    st = str(status).upper()
    if st in ("PASS", "SUPPORTED", "OK"):
        return f'<span class="badge ok">{_esc(st)}</span>'
    if st in ("PARTIAL", "WARN", "UNVERIFIED", "N/A", "TIE"):
        return f'<span class="badge warn">{_esc(st)}</span>'
    return f'<span class="badge fail">{_esc(st)}</span>'


def _render_single_result_card(idx: int, item: Dict[str, Any]) -> str:
    label = item.get("label", f"Run #{idx}")
    case_id = item.get("case_id", "-")
    scene = item.get("scene", "离线 Trace 评估")
    total_score = item["total_score"]
    gate = item["gate"]
    l1 = item["l1"]
    l2 = item["l2"]
    l3 = item["l3"]
    tel = l1["telemetry"]

    gate_html = (
        '<span class="badge ok">GATE PASS · 放行</span>'
        if gate == "PASS"
        else '<span class="badge fail">GATE BLOCK · 阻断</span>'
    )
    redline_banner = ""
    if l2.get("hallucination_block"):
        viols = "；".join(l2.get("red_line_violations") or ["触发数据幻觉或权限不诚实红线"])
        redline_banner = f"""
        <div class="alert-red">
          <strong>[金融合规红线阻断]</strong> {_esc(viols)}
        </div>"""

    # 耗时构成条
    tot_t = max(tel["total_duration_sec"], 0.01)
    llm_pct = min(100.0, round(tel["llm_duration_sec"] / tot_t * 100, 1))
    tool_pct = round(max(0.0, 100.0 - llm_pct), 1)

    # L1 表格
    l1_rows = "".join(
        f"""<tr>
          <td><strong>{_esc(c['name'])}</strong></td>
          <td>{_status_badge(c['status'])}</td>
          <td class="num">{c['score']} / {c['max_score']}</td>
          <td>{_esc(c['detail'])}</td>
        </tr>"""
        for c in l1["checks"]
    )

    # L2 对账表
    l2_rows = "".join(
        f"""<tr>
          <td>{_esc(c.get('claim',''))}</td>
          <td>{_status_badge(c.get('status',''))}</td>
          <td>{_esc(c.get('evidence',''))}</td>
        </tr>"""
        for c in l2.get("claims", [])
    )

    # L3 Checklist 表
    l3_rows = "".join(
        f"""<tr>
          <td class="num">#{c.get('point_id', i+1)}</td>
          <td>{_esc(c.get('point_text',''))}</td>
          <td>{_status_badge(c.get('status',''))}</td>
          <td>{_esc(c.get('evidence',''))}</td>
        </tr>"""
        for i, c in enumerate(l3.get("checklist_results", []))
    )

    dim_names = {
        "methodology": "分析方法论与降级逻辑",
        "transparency": "口径透明度与合规边界",
        "actionability": "销售询价可操作性",
        "presentation": "报告结构与呈现质量",
    }
    rubric_cards = ""
    for k, cname in dim_names.items():
        r = l3.get("rubric_scores", {}).get(k, {})
        rubric_cards += f"""
        <div class="mini-card">
          <div class="mini-head"><span>{cname}</span><strong class="mono">{r.get('score', '-')}/5</strong></div>
          <div class="mini-desc">{_esc(r.get('reason', ''))}</div>
        </div>"""

    strengths_li = "".join(f"<li>{_esc(x)}</li>" for x in l3.get("strengths", []))
    weaknesses_li = "".join(f"<li>{_esc(x)}</li>" for x in l3.get("weaknesses", []))

    return f"""
    <section class="eval-card" id="run-{idx}">
      <div class="eval-header">
        <div>
          <div class="eyebrow">#{idx} · {_esc(case_id)} · {_esc(scene)}</div>
          <h2>{_esc(label)}</h2>
          <div class="meta-line">Trace: <code>{_esc(os.path.basename(item['trace_path']))}</code> · 耗时 <strong class="mono">{tel['total_duration_sec']}s</strong> · 工具调用 <strong class="mono">{tel['total_tool_calls']}</strong> 次 · 模型轮次 <strong class="mono">{tel['assistant_turns']}</strong></div>
        </div>
        <div class="score-box">
          <div class="score-big {'danger' if gate != 'PASS' else ''}">{total_score:.1f}<span>/100</span></div>
          <div>{gate_html}</div>
        </div>
      </div>

      {redline_banner}

      <div class="subscore-strip">
        <div class="sub-item"><span>L1 工程体检</span><strong>{l1['score']} / 20</strong></div>
        <div class="sub-item"><span>L2 事实防幻觉</span><strong>{l2['score']} / 30</strong></div>
        <div class="sub-item"><span>L3 得分点 Checklist</span><strong>{l3['checklist_score']} / 30 ({l3['checklist_coverage_pct']}%)</strong></div>
        <div class="sub-item"><span>L3 业务 Rubric</span><strong>{l3['rubric_score']} / 20</strong></div>
      </div>

      <div class="latency-bar-wrap">
        <div class="bar-label">
          <span>耗时结构拆解（总计 {tel['total_duration_sec']}s）</span>
          <span class="mono">LLM等待 {tel['llm_duration_sec']}s ({llm_pct}%) ｜ 工具执行 {tel['tool_duration_sec']}s ({tool_pct}%)</span>
        </div>
        <div class="stacked-bar">
          <div class="seg-llm" style="width:{llm_pct}%"></div>
          <div class="seg-tool" style="width:{tool_pct}%"></div>
        </div>
      </div>

      <h3>L1 · 确定性代码体检（{l1['score']} / 20）</h3>
      <div class="table-wrap">
        <table>
          <thead><tr><th>检查项</th><th>状态</th><th class="num">得分</th><th>诊断详情</th></tr></thead>
          <tbody>{l1_rows}</tbody>
        </table>
      </div>

      <h3>L2 · 事实忠实度与金融防幻觉对账（{l2['score']} / 30）</h3>
      <p class="summary-note"><strong>权限诚实度：</strong>{_status_badge(l2['permission_honesty'])} {_esc(l2.get('permission_reason',''))} ｜ <strong>审计结论：</strong>{_esc(l2.get('audit_summary',''))}</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th>报告核心数字/口径声明</th><th>核验状态</th><th>Trace 证据池依据</th></tr></thead>
          <tbody>{l2_rows}</tbody>
        </table>
      </div>

      <h3>L3 · 业务得分点 Checklist 与四维 Rubric（{l3['score']} / 50）</h3>
      <p class="summary-note"><strong>裁判总评：</strong>{_esc(l3.get('summary_feedback',''))}</p>
      <div class="table-wrap">
        <table>
          <thead><tr><th class="num">编号</th><th>原子得分点</th><th>判定</th><th>原文证据 / 遗漏说明</th></tr></thead>
          <tbody>{l3_rows}</tbody>
        </table>
      </div>

      <div class="rubric-grid">{rubric_cards}</div>

      <div class="sw-grid">
        <div class="sw-box ok-box">
          <div class="sw-title">主要亮点</div>
          <ul>{strengths_li or '<li>无</li>'}</ul>
        </div>
        <div class="sw-box warn-box">
          <div class="sw-title">主要不足 / 改进点</div>
          <ul>{weaknesses_li or '<li>无明显不足</li>'}</ul>
        </div>
      </div>
    </section>
    """


def _render_pairwise_section(pairwise: Dict[str, Any], base_item: Dict[str, Any], cand_item: Dict[str, Any]) -> str:
    b_t = base_item["l1"]["telemetry"]["total_duration_sec"]
    c_t = cand_item["l1"]["telemetry"]["total_duration_sec"]
    diff_score = round(cand_item["total_score"] - base_item["total_score"], 1)
    diff_str = f"+{diff_score}" if diff_score > 0 else f"{diff_score}"
    consist_badge = (
        '<span class="badge ok">双向交换位置一致</span>'
        if pairwise["position_consistent"]
        else '<span class="badge warn">存在位置偏置，折中判平</span>'
    )
    return f"""
    <section class="ab-card">
      <div class="eyebrow">Pairwise A/B Blind Test · 双向盲测对比</div>
      <div class="ab-head">
        <h2>{_esc(pairwise['label_base'])} vs {_esc(pairwise['label_cand'])}</h2>
        <div><span class="badge brand" style="font-size:13px; padding:5px 12px;">盲测结论：{_esc(pairwise['verdict_label'])}</span> {consist_badge}</div>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>对比维度</th>
              <th class="num">{_esc(pairwise['label_base'])}</th>
              <th class="num">{_esc(pairwise['label_cand'])}</th>
              <th class="num">差值 (右 - 左)</th>
            </tr>
          </thead>
          <tbody>
            <tr><td><strong>综合总分</strong></td><td class="num"><strong>{base_item['total_score']:.1f}</strong></td><td class="num"><strong>{cand_item['total_score']:.1f}</strong></td><td class="num"><strong>{diff_str}</strong></td></tr>
            <tr><td>L1 工程体检 (20)</td><td class="num">{base_item['l1']['score']}</td><td class="num">{cand_item['l1']['score']}</td><td class="num">{round(cand_item['l1']['score']-base_item['l1']['score'],1):+.1f}</td></tr>
            <tr><td>L2 防幻觉对账 (30)</td><td class="num">{base_item['l2']['score']}</td><td class="num">{cand_item['l2']['score']}</td><td class="num">{round(cand_item['l2']['score']-base_item['l2']['score'],1):+.1f}</td></tr>
            <tr><td>L3 业务质量 (50)</td><td class="num">{base_item['l3']['score']}</td><td class="num">{cand_item['l3']['score']}</td><td class="num">{round(cand_item['l3']['score']-base_item['l3']['score'],1):+.1f}</td></tr>
            <tr><td>端到端耗时</td><td class="num">{b_t}s</td><td class="num">{c_t}s</td><td class="num">{round(c_t - b_t, 1):+.1f}s</td></tr>
          </tbody>
        </table>
      </div>
      <div class="sw-grid">
        <div class="sw-box">
          <div class="sw-title">Round 1（A={_esc(pairwise['label_base'])} 在前）→ 判 {_esc(pairwise['round1_base_first']['mapped'])}</div>
          <p>{_esc(pairwise['round1_base_first']['reason'])}</p>
        </div>
        <div class="sw-box">
          <div class="sw-title">Round 2（A={_esc(pairwise['label_cand'])} 在前）→ 判 {_esc(pairwise['round2_cand_first']['mapped'])}</div>
          <p>{_esc(pairwise['round2_cand_first']['reason'])}</p>
        </div>
      </div>
    </section>
    """


def generate_html_report(
    results: List[Dict[str, Any]],
    output_path: str,
    title: str = "Pi Agent 自动评测与体检报告",
    pairwise: Optional[Dict[str, Any]] = None,
) -> str:
    n = len(results)
    avg_score = round(sum(r["total_score"] for r in results) / max(n, 1), 1)
    pass_cnt = sum(1 for r in results if r["gate"] == "PASS")
    block_cnt = sum(1 for r in results if r["l2"].get("hallucination_block"))
    avg_dur = round(sum(r["l1"]["telemetry"]["total_duration_sec"] for r in results) / max(n, 1), 1)

    pairwise_html = ""
    if pairwise and len(results) >= 2:
        pairwise_html = _render_pairwise_section(pairwise, results[0], results[1])

    cards_html = "\n".join(_render_single_result_card(i + 1, item) for i, item in enumerate(results))

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{_esc(title)}</title>
  <style>
    :root {{
      --bg: #F7F5F0; --surface: #FFFFFF; --subtle: #F1EEE7;
      --ink: #1A1B1E; --muted: #5A5E69; --border: #E4DFD4;
      --brand: #9E1F24; --brand-soft: rgba(158,31,36,0.09);
      --ok: #1F6E43; --ok-soft: rgba(31,110,67,0.10);
      --warn: #B45309; --warn-soft: rgba(180,83,9,0.11);
      --fail: #B91C1C; --fail-soft: rgba(185,28,28,0.10);
      --blue: #1D4E89;
      --font-serif: "Source Han Serif SC","Noto Serif SC","Songti SC",Georgia,serif;
      --font-sans: "PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
      --font-mono: "JetBrains Mono","SF Mono",Menlo,monospace;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{ background: var(--bg); color: var(--ink); font-family: var(--font-sans); line-height: 1.7; padding: 36px 24px 80px; }}
    .wrap {{ max-width: 1120px; margin: 0 auto; }}
    header {{ border-bottom: 2px solid var(--ink); padding-bottom: 24px; margin-bottom: 32px; }}
    .eyebrow {{ font-family: var(--font-mono); font-size: 11.5px; font-weight: 700; letter-spacing: 0.07em; text-transform: uppercase; color: var(--brand); margin-bottom: 6px; }}
    h1 {{ font-family: var(--font-serif); font-size: 32px; line-height: 1.25; margin-bottom: 10px; }}
    h2 {{ font-family: var(--font-serif); font-size: 22px; margin-bottom: 6px; }}
    h3 {{ font-size: 16px; margin: 24px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--border); }}
    .meta-line {{ font-size: 13px; color: var(--muted); }}
    .mono {{ font-family: var(--font-mono); font-variant-numeric: tabular-nums; }}
    code {{ font-family: var(--font-mono); font-size: 12.5px; background: var(--subtle); color: var(--brand); padding: 2px 6px; border-radius: 4px; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 22px; }}
    .kpi {{ background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 16px 18px; }}
    .kpi-label {{ font-size: 12.5px; color: var(--muted); }}
    .kpi-val {{ font-family: var(--font-mono); font-size: 26px; font-weight: 700; margin-top: 4px; }}
    .kpi-val.ok {{ color: var(--ok); }} .kpi-val.fail {{ color: var(--fail); }} .kpi-val.brand {{ color: var(--brand); }}

    .ab-card, .eval-card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 26px 28px; margin-bottom: 28px; box-shadow: 0 2px 10px rgba(0,0,0,0.03); }}
    .ab-head, .eval-header {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; flex-wrap: wrap; margin-bottom: 16px; }}
    .score-box {{ text-align: right; }}
    .score-big {{ font-family: var(--font-mono); font-size: 38px; font-weight: 700; line-height: 1.1; color: var(--ok); }}
    .score-big.danger {{ color: var(--fail); }}
    .score-big span {{ font-size: 16px; color: var(--muted); font-weight: 400; }}

    .badge {{ display: inline-block; font-family: var(--font-mono); font-size: 11.5px; font-weight: 600; padding: 2px 8px; border-radius: 4px; white-space: nowrap; }}
    .badge.ok {{ background: var(--ok-soft); color: var(--ok); }}
    .badge.warn {{ background: var(--warn-soft); color: var(--warn); }}
    .badge.fail {{ background: var(--fail-soft); color: var(--fail); }}
    .badge.brand {{ background: var(--brand-soft); color: var(--brand); }}

    .alert-red {{ background: var(--fail-soft); border: 1px solid rgba(185,28,28,0.3); color: var(--fail); padding: 12px 16px; border-radius: 8px; margin-bottom: 16px; font-size: 13.5px; }}
    .subscore-strip {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; background: var(--subtle); padding: 14px 16px; border-radius: 8px; margin-bottom: 16px; }}
    .sub-item span {{ display: block; font-size: 12px; color: var(--muted); }}
    .sub-item strong {{ font-family: var(--font-mono); font-size: 15px; }}

    .latency-bar-wrap {{ margin-bottom: 16px; }}
    .bar-label {{ display: flex; justify-content: space-between; font-size: 12.5px; color: var(--muted); margin-bottom: 6px; flex-wrap: wrap; gap: 6px; }}
    .stacked-bar {{ display: flex; height: 12px; border-radius: 6px; overflow: hidden; background: var(--subtle); }}
    .seg-llm {{ background: var(--blue); }} .seg-tool {{ background: var(--ok); }}

    .table-wrap {{ overflow-x: auto; border: 1px solid var(--border); border-radius: 8px; margin-bottom: 16px; }}
    table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
    th {{ background: var(--subtle); text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); font-weight: 600; white-space: nowrap; }}
    td {{ padding: 10px 12px; border-bottom: 1px solid var(--border); vertical-align: top; color: #363940; }}
    tr:last-child td {{ border-bottom: none; }}
    .num {{ font-family: var(--font-mono); text-align: right; white-space: nowrap; }}
    .summary-note {{ font-size: 13.5px; color: var(--muted); margin-bottom: 12px; }}

    .rubric-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 12px; margin-bottom: 16px; }}
    .mini-card {{ background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 12px 14px; }}
    .mini-head {{ display: flex; justify-content: space-between; font-size: 13.5px; font-weight: 600; margin-bottom: 4px; }}
    .mini-desc {{ font-size: 12.5px; color: var(--muted); }}

    .sw-grid {{ display: grid; grid-template-columns: repeat(2, 1fr); gap: 14px; }}
    .sw-box {{ background: var(--bg); border: 1px solid var(--border); border-radius: 8px; padding: 14px 16px; font-size: 13px; }}
    .sw-box.ok-box {{ background: var(--ok-soft); border-color: rgba(31,110,67,0.2); }}
    .sw-box.warn-box {{ background: var(--warn-soft); border-color: rgba(180,83,9,0.2); }}
    .sw-title {{ font-weight: 700; margin-bottom: 6px; }}
    .sw-box ul {{ margin-left: 18px; }}
    .sw-box li {{ margin-bottom: 4px; }}

    @media (max-width: 820px) {{
      .kpi-grid, .subscore-strip, .rubric-grid, .sw-grid {{ grid-template-columns: 1fr; }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div class="eyebrow">Pi Agent Automated Evaluation Report</div>
      <h1>{_esc(title)}</h1>
      <div class="meta-line">生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ｜ 评分体系：L1 工程体检(20) + L2 防幻觉对账(30·红线一票否决) + L3 业务裁判(50)</div>
      <div class="kpi-grid">
        <div class="kpi"><div class="kpi-label">评测样本数</div><div class="kpi-val">{n}</div></div>
        <div class="kpi"><div class="kpi-label">平均综合得分</div><div class="kpi-val brand">{avg_score}</div></div>
        <div class="kpi"><div class="kpi-label">门禁放行 / 幻觉阻断</div><div class="kpi-val {'fail' if block_cnt else 'ok'}">{pass_cnt}/{n} · 阻断 {block_cnt}</div></div>
        <div class="kpi"><div class="kpi-label">平均端到端耗时</div><div class="kpi-val">{avg_dur}s</div></div>
      </div>
    </header>
    {pairwise_html}
    {cards_html}
  </div>
</body>
</html>"""

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_doc)
    return output_path
