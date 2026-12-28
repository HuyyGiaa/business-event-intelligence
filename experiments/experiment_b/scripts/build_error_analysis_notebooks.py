"""Write the Experiment B error-analysis notebooks (no outputs) into
experiments/notebooks/error_analysis/experiment_b/. Re-run after editing; execute with
``uv run --locked --extra cpu se363-exp-b error-analysis``.

Notebooks 01-05 cover the pre-registered matrix (B00-B07, B05-R); notebook 06 compares the post-hoc B08/B09 with B06;
notebook 07 the Experiment B Extension (BX01, BX02) with B06.
(01-05 were regenerated on 2026-12-28 from the notebooks this script had written, after the script file was lost to a
full disk; their cells are byte-identical to the executed analysis run 20261227T203256Z.)"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from nbbuild import code, md, write  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "experiments/notebooks/error_analysis/experiment_b"

SETUP = """
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from se363_experiment_b.analysis import compare, events, evidence, figures as F, overlap, participants, stats
from se363_experiment_b.analysis.nb import md, start
from se363_experiment_b.analysis.systems import IDS, DISPLAY, FAMILY
pd.set_option("display.max_columns", 40); pd.set_option("display.width", 200)
NB = "{nb}"
ctx = start(NB)
S, R, P, ev = ctx.systems, ctx.refs, ctx.preds, ctx.ev
"""

COMMON_NOTE = """
**Quy ước chung.**
- Mọi số liệu đều đọc từ file của run chính thức: metrics eval-v3 lưu lúc chấm, cùng prediction và article metrics.
  Không train, không inference, không dùng Test.
- Reference **do owner gán và duyệt** (một annotator, chưa đo inter-annotator agreement; đính chính 2026-12-28). Điểm số đo mức đồng thuận với bộ
  tham chiếu này.
- Mỗi hệ thống chỉ có một seed. Khoảng tin cậy (CI) là bootstrap 95% theo leakage group (2.000 lần, seed 318), chỉ
  phản ánh bất định do mẫu Dev, không phản ánh biến động giữa các seed.
- B05-R là **post-hoc repair** sau khi đã thấy kết quả Dev của B05. Vì vậy B05-R không thay thế B05 trong bất kỳ
  bảng nào.
"""


# ------------------------------------------------------------------------------------------------ 01
nb01 = [
    md("""
    # 01 — Experiment B: so sánh mô hình (Dev)

    Tổng hợp B00–B07 và B05-R theo cách làm của A09 (Experiment A):
    - phương pháp và kiến trúc, hyperparameter thực tế;
    - metric chính và phụ, kèm CI;
    - TP/FP/FN, JSON validity;
    - training, chi phí;
    - mức cải thiện so với B00;
    - paired bootstrap cho các cặp so sánh quan trọng.
    """),
    md(COMMON_NOTE),
    code(SETUP.format(nb="01_model_comparison")),
    md("""
    ## 0. Kiểm tra nguồn gốc số liệu

    Bước này chạy lại evaluator eval-v3 (không chỉnh sửa) trên prediction đã lưu của từng hệ thống. Bảng phân tích mức
    sự kiện phải cộng lại đúng TP/FP/FN chính thức. Nếu bất kỳ dòng nào không khớp, notebook dừng.
    """),
    code("""
    from se363_experiment_b.analysis.systems import rescore_check
    rescore = pd.DataFrame(rescore_check(S, ctx.ds, ev))
    counts = events.check_counts(S, R, P)
    display(rescore); display(counts[["experiment_id", "typed_tp", "typed_fp", "typed_fn", "official_typed", "identical"]])
    assert rescore.identical.all() and counts.identical.all(), "official metrics are not reproduced"
    ctx.table(rescore, "provenance_rescore_check", show=False); ctx.table(counts, "provenance_event_table_counts", show=False)
    """),
    md("""
    ## 1. Tổng quan phương pháp và run được dùng

    Mỗi hệ thống được gắn với run chính thức theo quy tắc cố định, không chọn theo điểm (xem
    `se363_experiment_b.analysis.systems`):
    - **B00:** run B0 của Phase 3.18, dùng lại nguyên trạng.
    - **B01–B04, B07:** run `full` duy nhất đã hoàn thành.
    - **B05, B06:** cặp `_dev_official`, variant theo `pair_decision.json`, được chốt trước khi chấm.
    - **B05-R:** `_dev_posthoc`.

    Các run smoke và gpu_smoke không bao giờ được đọc.
    """),
    code("""
    T = compare.metrics_table(S)
    overview = T[["experiment_id", "experiment", "family", "kind", "variant", "post_hoc", "run_id"]].copy()
    overview["approach"] = [S[e].approach for e in overview.experiment_id]
    ctx.table(overview, "systems_overview")
    """),
    md("""
    ## 2. Hyperparameter thực tế (đọc từ `config.json` của run)
    """),
    code("""
    H = compare.hyperparameters(S, ctx.root)
    ctx.table(H, "hyperparameters")
    """),
    md("""
    ## 3–9. Metric chính và phụ (Dev, 115 bài, 159 sự kiện tham chiếu)

    Metric chính là **typed event micro F1**. Một sự kiện chỉ khớp khi đúng loại và evidence chồng lấn ≥ 0,5 (gán
    ghép một-một tối ưu).
    """),
    code("""
    cols = ["experiment_id", "typed_p", "typed_r", "typed_f1", "typed_f1_ci_low", "typed_f1_ci_high", "typed_event_macro_f1",
            "detect_p", "detect_r", "detect_f1", "detect_f1_ci_low", "detect_f1_ci_high", "part_matched_f1", "part_e2e_f1",
            "evidence_token_f1", "exact_verbatim_grounding_rate", "normalized_grounding_rate", "ungrounded_evidence_rate",
            "zero_event_false_positive_rate", "event_count_mae", "matched_event_type_accuracy"]
    ctx.table(T[cols], "model_comparison_metrics")
    ctx.table(T[["experiment_id", "typed_tp", "typed_fp", "typed_fn", "articles_ok", "articles_partial", "articles_failed",
                 "article_failure_rate", "article_any_failure_rate"]], "tp_fp_fn_and_output_validity")
    """),
    code("""
    p = F.grouped_prf(T, ctx.fig_dir, "fig01_overall_typed_prf", "Typed event P / R / F1 trên Dev (F1 kèm CI95 bootstrap theo leakage group)")
    best = T.loc[T.typed_f1.idxmax()]
    ctx.figure(p, "fig01_overall_typed_prf", "Typed precision, recall, F1 của 9 hệ thống, CI95 của F1",
               "So sánh tổng thể (báo cáo, slide mở đầu)",
               f"{best.experiment_id} cao nhất (F1 {best.typed_f1:.3f}, CI [{best.typed_f1_ci_low:.3f}; {best.typed_f1_ci_high:.3f}]); "
               f"B05 gốc bằng 0, B05-R {T.set_index('experiment_id').typed_f1['B05R']:.3f}.", NB)
    """),
    code("""
    tf = T[["experiment_id", "family", "typed_tp", "typed_fp", "typed_fn"]].rename(columns={"typed_tp": "TP", "typed_fp": "FP", "typed_fn": "FN"})
    p = F.stacked(tf, ["TP", "FP", "FN"], [F.PAIR["f1"], F.PALETTE[7], "#8a8a8a"], ctx.fig_dir, "fig05_tp_fp_fn",
                  "Typed TP / FP / FN trên Dev (159 sự kiện tham chiếu)", "số sự kiện")
    lo = tf[tf.experiment_id != "B05"].loc[lambda d: d.FP.idxmin()]
    ctx.figure(p, "fig05_tp_fp_fn", "Số TP, FP, FN typed của từng hệ thống", "Giải thích precision/recall bằng số tuyệt đối",
               f"FP thấp nhất (trừ B05 không sinh sự kiện nào) ở {lo.experiment_id} ({lo.FP}); FN của mọi hệ thống ≥ {tf.FN.min()} trên 159: recall là điểm yếu chung.", NB)
    """),
    md("""
    ## 13–14. Khoảng tin cậy và mức cải thiện so với B00

    Không suy luận ý nghĩa thống kê từ việc hai CI riêng lẻ có chồng lấn hay không. Thay vào đó, notebook dùng
    **paired bootstrap**: hai hệ thống được tính trên cùng các leakage group được lấy mẫu lại, với cùng số lần lặp và
    seed của evaluator. `share_le_0` là tỷ lệ số lần lặp mà chênh lệch ≤ 0, đây là chỉ báo mô tả chứ không phải
    p-value hiệu chỉnh cho nhiều phép so sánh. Các cặp đã được chốt trước:
    - mỗi hệ thống so với B00;
    - B06 với B03 (SFT tốt nhất so với prompting tốt nhất);
    - B04 với B01 (RQ3);
    - B05-R với B06 (cùng dữ liệu refit 920 bài);
    - B05-R với B05.
    """),
    code("""
    pairs = [(e, "B00") for e in IDS if e != "B00"] + [("B06", "B03"), ("B04", "B01"), ("B03", "B01"), ("B07", "B01"),
             ("B05R", "B06"), ("B05R", "B05"), ("B02", "B01")]
    rows = []
    for a, b in pairs:
        r = stats.paired_bootstrap(S[a].article_rows, S[b].article_rows, ev.bootstrap_resamples, ev.bootstrap_seed)
        rows.append({"a": a, "b": b, "f1_a": T.set_index("experiment_id").typed_f1[a], "f1_b": T.set_index("experiment_id").typed_f1[b],
                     "difference": r["difference"], "ci_low": r["ci95"][0], "ci_high": r["ci95"][1], "share_le_0": r["share_le_0"],
                     "units": r["units"]})
    PB = pd.DataFrame(rows)
    PB["ci_excludes_0"] = (PB.ci_low > 0) | (PB.ci_high < 0)
    ctx.table(PB, "paired_bootstrap_typed_f1")
    """),
    code("""
    D = T[["experiment_id", "family", "typed_f1", "delta_f1_vs_b00", "relative_f1_vs_b00_pct"]].copy()
    vs0 = PB[PB.b == "B00"].set_index("a")
    D["ci_low"] = [vs0.ci_low.get(e, 0.0) for e in D.experiment_id]
    D["ci_high"] = [vs0.ci_high.get(e, 0.0) for e in D.experiment_id]
    D = D[D.experiment_id != "B00"].reset_index(drop=True)
    ctx.table(D, "improvement_over_b00")
    p = F.family_bars(D, "delta_f1_vs_b00", ctx.fig_dir, "fig02_f1_delta_vs_b00",
                      "Chênh lệch typed F1 so với B00 (CI95 paired bootstrap theo leakage group)", "ΔF1 so với B00",
                      lo="ci_low", hi="ci_high", fmt="{:+.3f}", zero_line=True)
    sig = list(D[D.ci_low > 0].experiment_id)
    ctx.figure(p, "fig02_f1_delta_vs_b00", "ΔF1 tuyệt đối so với B00, CI paired bootstrap",
               "Trả lời 'phương pháp nào cải thiện so với baseline'",
               f"Chỉ {', '.join(sig) or 'không hệ thống nào'} có CI paired loại trừ 0; các biến thể prompting còn lại không tách được khỏi B00 trên 115 bài Dev.", NB)
    """),
    md("""
    ## 11. Training: loss, best epoch, early stopping (B05, B05-R, B06)

    Model được chọn theo inner-val loss: inner-val là phần tách theo nhóm từ Train, không phải Dev. Sau đó refit trên
    toàn bộ 920 bài Train với số epoch bằng best epoch. Loss của ViT5 và của Qwen3 là token cross-entropy trên hai
    tokenizer khác nhau, nên **không so sánh được độ lớn tuyệt đối** giữa hai họ model.
    """),
    code("""
    TR = compare.training_table(S)
    ctx.table(TR, "training_summary")
    hist = {e: compare.history(S[e]) for e in ("B05", "B05R", "B06")}
    p = F.training_curves(hist, ctx.fig_dir, "fig14_training_curves", "Train / inner-val loss theo epoch (inner phase; nét đứt = best epoch)")
    b5, b5r = TR[(TR.experiment_id == "B05") & (TR.phase == "inner")].iloc[0], TR[(TR.experiment_id == "B05R") & (TR.phase == "inner")].iloc[0]
    ctx.figure(p, "fig14_training_curves", "Đường loss train/inner-val của B05, B05-R, B06",
               "Minh hoạ quá trình train và early stopping",
               f"B05 và B05-R cùng dừng ở epoch {int(b5.epochs_run)} (best {int(b5.best_epoch)}), nhưng inner-val loss best của B05-R là "
               f"{b5r.best_inner_val_loss:.3f} so với {b5.best_inner_val_loss:.3f} của B05: phần loss không giảm của B05 nằm ở các token mới.", NB)
    """),
    md("""
    ## 12, 15. Chi phí, thời gian, thông lượng và trade-off

    - **Thời gian Dev:** wall time của các pass vLLM (batch). Đây là cách đo khác với latency của từng bài, nên chỉ so
      sánh được giữa các hệ thống dùng vLLM.
    - **Chi phí:** thời gian đo được × giá cấu hình 0,461 USD/giờ, giống A09.
    - **B05/B05-R:** thời gian sinh Dev (HF generate) không được ghi trong summary của run, nên để trống, không ước
      lượng thay.
    - **Chi phí thuê thực tế** (gồm setup, tải về, băng thông) nằm ở mức chiến dịch, xem
      `EXPERIMENT_B_DEV_RESULTS_vi.md` §5 và §9.6.
    """),
    code("""
    EF = compare.efficiency(S, ctx.root)
    ctx.table(EF, "efficiency_cost")
    TC = T[["experiment_id", "family", "typed_f1"]].merge(EF, on="experiment_id")
    TC["total_measured_cost_usd"] = TC[["dev_generation_cost_usd", "training_cost_usd"]].sum(axis=1, min_count=1)
    plot = TC.dropna(subset=["total_measured_cost_usd"])
    plot = plot[plot.total_measured_cost_usd > 0]
    p = F.scatter_cost(plot, "total_measured_cost_usd", "typed_f1", ctx.fig_dir, "fig16_cost_vs_f1",
                       "Typed F1 Dev và chi phí GPU đo được (train + sinh Dev, giá 0,461 USD/giờ)",
                       "chi phí đo được (USD, thang log)", "typed micro F1 (Dev)")
    b6 = TC.set_index("experiment_id").loc["B06"]; b3 = TC.set_index("experiment_id").loc["B03"]
    ctx.figure(p, "fig16_cost_vs_f1", "Trade-off chất lượng và chi phí đo được",
               "Thảo luận chi phí và lợi ích của SFT",
               f"B06 tốn {b6.total_measured_cost_usd:.2f} USD đo được (chủ yếu là train) để đạt F1 {b6.typed_f1:.3f}; B03 đạt {b3.typed_f1:.3f} với "
               f"{b3.total_measured_cost_usd:.4f} USD sinh Dev. B05/B05-R không có thời gian sinh Dev nên chỉ tính chi phí train.", NB)
    """),
    md("""
    ## 10, 15. B05 gốc và B05-R
    """),
    code("""
    keys = ["typed_p", "typed_r", "typed_f1", "detect_f1", "part_matched_f1", "evidence_token_f1", "exact_verbatim_grounding_rate",
            "article_failure_rate"]
    bb = T.set_index("experiment_id").loc[["B05", "B05R", "B06"], keys].T.reset_index().rename(columns={"index": "metric"})
    ctx.table(bb, "b05_vs_b05r_vs_b06")
    F.setup(); fig, ax = plt.subplots(figsize=(9, 3.8)); w = 0.27
    cols3 = {"B05": "#8a8a8a", "B05R": F.FAMILY_COLORS["repair"], "B06": F.FAMILY_COLORS["sft"]}
    for k, e in enumerate(("B05", "B05R", "B06")):
        bars = ax.bar(np.arange(len(keys)) + (k - 1) * w, bb[e].fillna(0), w - 0.03, color=cols3[e], label=e,
                      hatch="//" if e == "B05R" else None, edgecolor="white")
        for b, v in zip(bars, bb[e]):
            ax.annotate("n/a" if pd.isna(v) else f"{v:.2f}", (b.get_x() + b.get_width() / 2, b.get_height()), xytext=(0, 2),
                        textcoords="offset points", ha="center", fontsize=6)
    ax.set_xticks(range(len(keys)), keys, rotation=25, ha="right"); ax.set_ylim(0, 1.1); ax.set_ylabel("giá trị (Dev)"); ax.text(0.99, -0.42, "n/a = không xác định (B05 không có dự đoán)", transform=ax.transAxes, ha="right", fontsize=7)
    ax.set_title("B05 gốc, B05-R (post-hoc repair) và B06 trên Dev"); ax.legend(loc="upper left", fontsize=8)
    p = F.save(fig, ctx.fig_dir, "fig15_b05_vs_b05r", bb)
    ctx.figure(p, "fig15_b05_vs_b05r", "Metric chính của B05, B05-R, B06",
               "Minh hoạ tác động của bản sửa tokenizer và khoảng cách còn lại so với B06",
               f"Bản sửa đưa typed F1 từ 0 lên {T.set_index('experiment_id').typed_f1['B05R']:.3f}, nhưng tỷ lệ bài có output lỗi vẫn là "
               f"{T.set_index('experiment_id').article_failure_rate['B05R']:.0%} (cắt ở max_new_tokens) và vẫn thấp hơn B06.", NB)
    """),
    md("""
    ## Lưu kết quả của notebook
    """),
    code("""
    ctx.run.write_json("metrics/model_comparison.json", {
        "systems": T.to_dict(orient="records"), "paired_bootstrap": PB.to_dict(orient="records"),
        "training": TR.to_dict(orient="records"), "efficiency": EF.to_dict(orient="records"),
        "provenance": {"rescore_identical": bool(rescore.identical.all()), "event_tables_identical": bool(counts.identical.all())},
        "notes": {"seed_variance": "not estimated: one seed per system", "b05r": "post-hoc repair, separate from B05",
                  "b05_b05r_generation_time": "not recorded in the run summaries"}})
    from se363_experiment_b.analysis import earun
    for col in ("dev_generation_seconds", "peak_gpu_reserved_gib", "dev_prompt_tokens", "training_seconds"):
        miss = list(EF[EF[col].isna()].experiment_id)
        if miss:
            earun.note(ctx.run, "missing_or_not_applicable", col,
                       {"systems": miss, "reason": "training_seconds: prompting systems do not train" if col == "training_seconds"
                        else "not recorded in the run summaries; left empty, not estimated"})
    earun.note(ctx.run, "missing_or_not_applicable", "seed_variance", "not estimated: one training/decoding seed per system")
    earun.note(ctx.run, "missing_or_not_applicable", "test_metrics", "Test split locked; not accessed")
    md("Đã ghi `metrics/model_comparison.json`, các bảng trong `tables/` và các mục thiếu/không áp dụng vào manifest.")
    """),
]


# ------------------------------------------------------------------------------------------------ 02
nb02 = [
    md("""
    # 02 — Event error analysis (Dev)

    Mục tiêu chính: tìm hiểu **vì sao recall của B06 còn thấp**, và so sánh với các hệ thống khác.

    **Hai lớp số liệu, không trộn lẫn:**
    - **Số chính thức** (P/R/F1 theo loại, theo nhóm độ dài, số sự kiện, nguồn, confusion matrix) lấy thẳng từ output
      của evaluator eval-v3.
    - **Nhãn lỗi chẩn đoán** được tính bằng đúng hàm matching của evaluator, cùng ngưỡng và cùng trọng số. Phần này chỉ
      để giải thích, không thay đổi metric.
    """),
    md(COMMON_NOTE),
    code(SETUP.format(nb="02_event_error_analysis")),
    md("""
    ## A. Theo event type (số chính thức `typed_per_type`)
    """),
    code("""
    PT = events.per_type(S)
    ctx.table(PT, "per_event_type_metrics", show=False)
    f1 = PT.pivot(index="experiment_id", columns="event_type", values="f1").loc[list(S), list(events.EVENT_TYPES)]
    sup = PT[PT.experiment_id == "B06"].set_index("event_type").support
    f1.columns = [f"{c}\\n(n={int(sup[c])})" for c in f1.columns]
    display(PT.pivot(index="event_type", columns="experiment_id", values="f1")[list(S)])
    p = F.heatmap(f1, ctx.fig_dir, "fig03_per_type_f1_heatmap", "Typed F1 theo event type (Dev; n = số sự kiện tham chiếu)",
                  "event type", "hệ thống", figsize=(9, 4.8), data=PT)
    b6 = PT[PT.experiment_id == "B06"].set_index("event_type")
    worst = b6.f1.idxmin(); bestt = b6.f1.idxmax()
    ctx.figure(p, "fig03_per_type_f1_heatmap", "Heatmap F1 theo loại × hệ thống", "Xác định loại sự kiện khó",
               f"Với B06, loại tốt nhất là {bestt} (F1 {b6.f1[bestt]:.2f}, n={int(b6.support[bestt])}), kém nhất là {worst} "
               f"(F1 {b6.f1[worst]:.2f}, n={int(b6.support[worst])}).", NB)
    """),
    code("""
    F.setup(); fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    sel = ["B00", "B03", "B05R", "B06"]
    for ax, m in zip(axes, ("precision", "recall")):
        mat = PT[PT.experiment_id.isin(sel)].pivot(index="event_type", columns="experiment_id", values=m).loc[list(events.EVENT_TYPES), sel]
        w = 0.2
        for k, e in enumerate(sel):
            ax.bar(np.arange(6) + (k - 1.5) * w, mat[e].fillna(0), w - 0.02, color=F.FAMILY_COLORS[FAMILY[e]], edgecolor="white",
                   hatch="//" if e == "B05R" else ("xx" if e == "B00" else None), label=e)
        ax.set_xticks(range(6), [f"{t}\\n(n={int(sup[t])})" for t in events.EVENT_TYPES], rotation=30, ha="right", fontsize=7)
        ax.set_title(m.capitalize()); ax.set_ylim(0, 1)
    axes[0].set_ylabel("giá trị (Dev)"); axes[1].legend(fontsize=8)
    fig.suptitle("Precision và recall theo event type: B00, B03, B05-R, B06")
    p = F.save(fig, ctx.fig_dir, "fig04_per_type_precision_recall", PT[PT.experiment_id.isin(sel)])
    gap = (b6.precision - b6.recall).sort_values(ascending=False)
    ctx.figure(p, "fig04_per_type_precision_recall", "P và R theo loại cho 4 hệ thống đại diện",
               "Cho thấy recall (không phải precision) là nút thắt của B06",
               f"B06 có precision > recall ở {int((gap > 0).sum())}/6 loại; chênh lớn nhất ở {gap.index[0]} (P {b6.precision[gap.index[0]]:.2f} vs R {b6.recall[gap.index[0]]:.2f}).", NB)
    """),
    md("""
    ## B. Theo số sự kiện trong bài (bin của evaluator: 0 / 1 / 2 / ≥ 3)

    - `count_bias` là trung bình (dự đoán − tham chiếu); giá trị âm nghĩa là sinh thiếu sự kiện.
    - `under_rate` / `over_rate` là tỷ lệ bài bị sinh thiếu / sinh thừa.
    - `exact_count_rate` là tỷ lệ bài dự đoán đúng số sự kiện.
    """),
    code("""
    EC = events.by_group(S, "event_count_bin")
    order = ["<1", "[1,2)", "[2,3)", ">=3"]; names = {"<1": "0", "[1,2)": "1", "[2,3)": "2", ">=3": "≥3"}
    EC["bin"] = EC.event_count_bin.map(names)
    ctx.table(EC, "by_event_count")
    rec = EC.pivot(index="experiment_id", columns="event_count_bin", values="recall").loc[list(S), order[1:]]
    n = EC[EC.experiment_id == "B06"].set_index("event_count_bin")
    rec.columns = [f"{names[c]} sự kiện\\n({int(n.articles[c])} bài, {int(n.reference_events[c])} sự kiện)" for c in rec.columns]
    p = F.heatmap(rec, ctx.fig_dir, "fig06_recall_by_event_count", "Typed recall theo số sự kiện tham chiếu trong bài (Dev)",
                  "số sự kiện trong bài", "hệ thống", figsize=(8, 4.6), data=EC)
    b6 = EC[EC.experiment_id == "B06"].set_index("event_count_bin")
    ctx.figure(p, "fig06_recall_by_event_count", "Recall theo bin số sự kiện", "Kiểm tra multi-event recall",
               f"Recall của B06 giảm từ {b6.recall['[1,2)']:.2f} (bài 1 sự kiện) xuống {b6.recall['[2,3)']:.2f} (2) và {b6.recall['>=3']:.2f} (≥3); "
               f"ở bài ≥3 sự kiện B06 sinh thiếu trong {b6.under_rate['>=3']:.0%} số bài (lệch trung bình {b6.count_bias['>=3']:+.2f} sự kiện/bài).", NB)
    """),
    code("""
    sel = ["B00", "B03", "B06", "B07"]
    F.setup(); fig, axes = plt.subplots(1, len(sel), figsize=(12, 3.4), sharey=True)
    rows = []
    for ax, e in zip(axes, sel):
        a = pd.DataFrame(S[e].article_rows); d = (a.predicted_events - a.reference_events).clip(-4, 4)
        vc = d.value_counts().reindex(range(-4, 5), fill_value=0)
        ax.bar(vc.index, vc.values, 0.7, color=F.FAMILY_COLORS[FAMILY[e]], edgecolor="white")
        ax.axvline(0, color="#999999", linewidth=1); ax.set_title(f"{e} (MAE {S[e].metrics['event_count_mae']:.2f})")
        ax.set_xlabel("dự đoán − tham chiếu (cắt ở ±4)")
        rows += [{"experiment_id": e, "count_error": int(k), "articles": int(v)} for k, v in vc.items()]
    axes[0].set_ylabel("số bài")
    fig.suptitle("Phân phối sai số số lượng sự kiện mỗi bài (Dev, 115 bài)")
    p = F.save(fig, ctx.fig_dir, "fig09_event_count_error_distribution", pd.DataFrame(rows))
    a6 = pd.DataFrame(S["B06"].article_rows); dd = a6.predicted_events - a6.reference_events
    ctx.figure(p, "fig09_event_count_error_distribution", "Histogram (dự đoán − tham chiếu) mỗi bài", "Thiên hướng sinh thiếu/thừa",
               f"B06 sinh thiếu ở {int((dd < 0).sum())} bài, thừa ở {int((dd > 0).sum())} bài; các hệ thống prompting phân tán hai phía hơn.", NB)
    """),
    md("""
    ## C. Theo độ dài bài và vị trí sự kiện

    - **Độ dài:** dùng các bin của evaluator (`length_bin_edges` = 3.021 và 4.736 ký tự `clean_content`), tức tam phân
      vị của Train. Các bin này được chốt trước khi chấm Dev.
    - **Vị trí:** lấy theo excerpt tham chiếu đầu tiên tìm thấy trong bài: tiêu đề, hoặc phần ba đầu / giữa / cuối của
      `clean_content`.
    - **`position_rank`:** thứ tự của sự kiện trong bài, xếp theo vị trí đó (0 là sự kiện xuất hiện sớm nhất). Đây là
      thước đo gần đúng cho câu hỏi "sự kiện chính hay sự kiện phụ", vì guideline không quy định thứ tự liệt kê.
    """),
    code("""
    LB = events.by_group(S, "length_bin"); lorder = ["<3021", "[3021,4736)", ">=4736"]
    ctx.table(LB, "by_article_length")
    n = LB[LB.experiment_id == "B06"].set_index("length_bin")
    for metric, fig_name in (("recall", "fig07_recall_by_length"), ("f1", "fig07b_f1_by_length")):
        mat = LB.pivot(index="experiment_id", columns="length_bin", values=metric).loc[list(S), lorder]
        mat.columns = [f"{c} ký tự\\n({int(n.articles[c])} bài, {int(n.reference_events[c])} sự kiện)" for c in mat.columns]
        p = F.heatmap(mat, ctx.fig_dir, fig_name, f"Typed {metric} theo độ dài bài (tam phân vị Train, Dev)", "độ dài clean_content",
                      "hệ thống", figsize=(8, 4.6), data=LB)
        b6 = LB[LB.experiment_id == "B06"].set_index("length_bin")
        ctx.figure(p, fig_name, f"{metric} theo bin độ dài", "Kiểm tra ảnh hưởng của độ dài (giả thuyết B08)",
                   f"B06 {metric}: {b6[metric]['<3021']:.2f} (ngắn) / {b6[metric]['[3021,4736)']:.2f} (vừa) / {b6[metric]['>=4736']:.2f} (dài); "
                   f"FN tương ứng {int(b6.fn['<3021'])} / {int(b6.fn['[3021,4736)'])} / {int(b6.fn['>=4736'])}.", NB)
    """),
    code("""
    POS = events.recall_by(R, "position"); RANK = events.recall_by(R.assign(position_rank=R.position_rank.clip(upper=2)), "position_rank")
    ctx.table(POS, "recall_by_evidence_position", show=False); ctx.table(RANK, "recall_by_position_rank", show=False)
    display(POS.pivot(index="experiment_id", columns="position", values="recall").loc[list(S)])
    display(RANK.pivot(index="experiment_id", columns="position_rank", values="recall").loc[list(S)])
    b6 = POS[POS.experiment_id == "B06"].set_index("position"); r6 = RANK[RANK.experiment_id == "B06"].set_index("position_rank")
    md(f"B06: recall {b6.recall.get('start', float('nan')):.2f} khi evidence ở phần ba đầu bài (n={int(b6.support.get('start', 0))}), "
       f"{b6.recall.get('middle', float('nan')):.2f} ở giữa (n={int(b6.support.get('middle', 0))}), {b6.recall.get('end', float('nan')):.2f} ở cuối "
       f"(n={int(b6.support.get('end', 0))}). Theo thứ tự trong bài: sự kiện đầu tiên {r6.recall[0]:.2f} (n={int(r6.support[0])}), "
       f"thứ hai {r6.recall[1]:.2f} (n={int(r6.support[1])}), thứ ba trở đi {r6.recall[2]:.2f} (n={int(r6.support[2])}). "
       "Vị trí và thứ tự **trùng nhau một phần** (sự kiện phụ thường nằm sau), nên bảng dưới tách riêng sự kiện đầu tiên của bài.")
    first = R[R.position_rank == 0]; later = R[R.position_rank > 0]
    sep = pd.concat([events.recall_by(first, "position").assign(subset="sự kiện đầu tiên của bài"),
                     events.recall_by(later, "position").assign(subset="sự kiện thứ 2 trở đi")])
    ctx.table(sep[sep.experiment_id.isin(["B03", "B06", "B07"])], "recall_by_position_split_by_rank")
    """),
    md("""
    ## D. Theo nguồn báo (số chính thức `by_source`)

    Nhiều nguồn chỉ có vài bài. Bảng có kèm số bài và số sự kiện; không kết luận về các nguồn có ít hơn 10 sự kiện.
    """),
    code("""
    SRC = events.by_group(S, "source")
    ctx.table(SRC, "by_news_source", show=False)
    n = SRC[SRC.experiment_id == "B06"].set_index("source").sort_values("reference_events", ascending=False)
    mat = SRC.pivot(index="experiment_id", columns="source", values="f1").loc[list(S), list(n.index)]
    mat.columns = [f"{c}\\n({int(n.articles[c])} bài/{int(n.reference_events[c])} sk)" for c in mat.columns]
    p = F.heatmap(mat, ctx.fig_dir, "fig08_f1_by_source", "Typed F1 theo nguồn báo (Dev; bài / sự kiện tham chiếu)", "nguồn", "hệ thống",
                  figsize=(11, 4.8), data=SRC)
    big = n[n.reference_events >= 10]
    ctx.figure(p, "fig08_f1_by_source", "F1 theo nguồn", "Kiểm tra độ ổn định theo nguồn (mô tả)",
               f"Chỉ {len(big)} nguồn có ≥ 10 sự kiện tham chiếu; với B06, F1 trên các nguồn này dao động "
               f"{big.f1.min():.2f}–{big.f1.max():.2f}. Các nhóm nhỏ không đủ để kết luận.", NB)
    display(n[["articles", "reference_events", "precision", "recall", "f1"]])
    """),
    md("""
    ## E. Phân loại lỗi (một nhãn chính cho mỗi đơn vị, mỗi phía)

    Định nghĩa nhãn nằm trong `se363_experiment_b.analysis.events`.
    - **Phía tham chiếu** giải thích FN: `correct`, `wrong_type`, `evidence_mismatch`, `missing`, `invalid_output`.
    - **Phía dự đoán** giải thích FP: `correct`, `wrong_type`, `duplicate`, `evidence_mismatch`, `spurious`.

    Một cặp sai loại tạo ra một FN và một FP, nên **hai phía được báo cáo riêng và không bao giờ cộng gộp**. Số
    `wrong_type` của hai phía có thể chênh nhau một chút: phép gán theo loại (typed) và phép gán không theo loại
    (detection) là hai phép gán tối ưu độc lập của evaluator.
    """),
    code("""
    RL = events.label_counts(R, events.REF_LABELS).reindex(list(S)).fillna(0).astype(int)
    PL = events.label_counts(P, events.PRED_LABELS).reindex(list(S)).fillna(0).astype(int)
    ctx.table(RL.reset_index(), "error_labels_reference_side"); ctx.table(PL.reset_index(), "error_labels_prediction_side")
    fnp = RL.drop(columns=["correct", "total"]).reset_index()
    p = F.stacked(fnp, ["missing", "evidence_mismatch", "wrong_type", "invalid_output"],
                  ["#8a8a8a", F.PALETTE[3], F.PALETTE[7], F.PALETTE[6]], ctx.fig_dir, "fig18a_fn_breakdown_all",
                  "Nguyên nhân FN theo hệ thống (nhãn chẩn đoán, phía tham chiếu)", "số sự kiện tham chiếu bị bỏ lỡ")
    b6 = RL.loc["B06"]
    ctx.figure(p, "fig18a_fn_breakdown_all", "FN chia theo nhãn lỗi", "Phân biệt bỏ sót / sai loại / lệch evidence / output lỗi",
               f"B06: {b6.missing} missing, {b6.evidence_mismatch} evidence mismatch, {b6.wrong_type} wrong type, {b6.invalid_output} invalid trong "
               f"{159 - b6.correct} FN: phần lớn FN của B06 là sự kiện không được sinh ra.", NB)
    """),
    code("""
    r6 = R[(R.experiment_id == "B06") & (~R.typed_match)].copy()
    r6["position_group"] = np.where(r6.position_rank == 0, "sự kiện đầu tiên", "sự kiện thứ 2+")
    tab = r6.groupby(["length_bin", "position_group", "label"]).size().unstack(fill_value=0).reset_index()
    for c in ("missing", "evidence_mismatch", "wrong_type"):
        if c not in tab: tab[c] = 0
    tab["group"] = tab.length_bin + " · " + tab.position_group
    tab = tab.assign(_l=tab.length_bin.map({"<3021": 0, "[3021,4736)": 1, ">=4736": 2})).sort_values(["_l", "position_group"]).drop(columns="_l")
    ctx.table(tab, "b06_fn_by_length_and_rank")
    p = F.stacked(tab, ["missing", "evidence_mismatch", "wrong_type"], ["#8a8a8a", F.PALETTE[3], F.PALETTE[7]], ctx.fig_dir,
                  "fig18_b06_missing_event_breakdown", "FN của B06 theo độ dài bài × thứ tự sự kiện và nhãn lỗi", "số FN",
                  xcol="group", horizontal=True, figsize=(9, 4.2))
    sec = r6[r6.position_group == "sự kiện thứ 2+"]
    ctx.figure(p, "fig18_b06_missing_event_breakdown", "FN của B06 theo độ dài và thứ tự", "Nền cho giả thuyết B08/B09",
               f"{len(sec)}/{len(r6)} FN của B06 là sự kiện thứ 2 trở đi của bài; {int((r6.length_bin == '>=4736').sum())} FN nằm ở bài dài nhất.", NB)
    """),
    md("""
    ### Confusion matrix của event type (evaluator, theo cặp detection-matched)

    - Hàng là loại tham chiếu, cột là loại dự đoán.
    - Cột `MISSING` là sự kiện tham chiếu không được match.
    - Hàng `SPURIOUS` là dự đoán không được match.
    """),
    code("""
    for e in ("B06", "B03"):
        cm = events.confusion(S[e])
        ctx.table(cm.reset_index().rename(columns={"index": "reference_type"}), f"confusion_{e}", show=False)
        p = F.heatmap(cm, ctx.fig_dir, f"fig10_confusion_{e}", f"Confusion event type của {e} (Dev; hàng = tham chiếu, cột = dự đoán)",
                      "loại dự đoán", "loại tham chiếu", vmin=0, vmax=float(cm.to_numpy().max()), fmt="{:.0f}", figsize=(8, 5.2),
                      data=cm.reset_index().rename(columns={"index": "reference_type"}))
        off = cm.iloc[:6, :6].astype(int).copy(); off = off.where(~np.eye(len(off), dtype=bool), 0)
        i, j = np.unravel_index(off.to_numpy().argmax(), off.shape)
        ctx.figure(p, f"fig10_confusion_{e}", f"Confusion matrix {e}", "Loại dễ nhầm",
                   f"{e}: nhầm phổ biến nhất là {off.index[i]} → {off.columns[j]} ({int(off.iloc[i, j])} cặp); cột MISSING có {int(cm['MISSING'].sum())} sự kiện.", NB)
    """),
    code("""
    summary = {
        "reference_side_labels": RL.reset_index().to_dict(orient="records"),
        "prediction_side_labels": PL.reset_index().to_dict(orient="records"),
        "by_event_count": EC.to_dict(orient="records"), "by_length": LB.to_dict(orient="records"),
        "recall_by_position": POS.to_dict(orient="records"), "recall_by_rank": RANK.to_dict(orient="records"),
        "label_definitions": events.__doc__,
    }
    ctx.run.write_json("metrics/error_summary.json", summary)
    md("Đã ghi `metrics/error_summary.json`.")
    """),
]


# ------------------------------------------------------------------------------------------------ 03
nb03 = [
    md("""
    # 03 — Participant & evidence analysis (Dev)

    - **A.** Participant: matched và end-to-end; B01 so với B04 cho RQ3 (candidate COMPANY từ A06).
    - **B.** Evidence: grounding, chồng lấn token, độ dài excerpt, evidence mismatch.
    - **C.** B05 và B05-R.
    """),
    md(COMMON_NOTE),
    code(SETUP.format(nb="03_participant_evidence_analysis")),
    md("""
    ## A. Participant metrics

    - **matched:** chấm trên các cặp sự kiện được match ở bước detection, không xét loại. Đo chất lượng participant
      khi sự kiện đã được tìm thấy.
    - **end-to-end:** chấm trên các cặp match theo loại (typed). Participant của FP được tính là FP, của FN được tính
      là FN.
    """),
    code("""
    PM = participants.participant_metrics(S)
    ctx.table(PM, "participant_metrics")
    tbl = PM[["experiment_id", "matched_f1", "e2e_f1"]].copy(); tbl["family"] = [FAMILY[e] for e in tbl.experiment_id]
    F.setup(); fig, ax = plt.subplots(figsize=(10, 4)); w = 0.38; xs = np.arange(len(tbl))
    for k, (c, lab) in enumerate((("matched_f1", "matched (trên sự kiện đã match)"), ("e2e_f1", "end-to-end"))):
        bars = ax.bar(xs + (k - 0.5) * w, tbl[c], w - 0.03, color=F.PALETTE[2] if k == 0 else F.PALETTE[6], label=lab)
        for b in bars:
            ax.annotate(f"{b.get_height():.2f}", (b.get_x() + b.get_width() / 2, b.get_height()), xytext=(0, 2), textcoords="offset points", ha="center", fontsize=7)
    ax.set_xticks(xs, tbl.experiment_id); ax.set_ylim(0, 1); ax.set_ylabel("participant F1 (Dev)"); ax.legend(fontsize=8)
    ax.set_title("Participant F1: trên sự kiện đã match và end-to-end")
    p = F.save(fig, ctx.fig_dir, "fig11_participant_comparison", tbl)
    pm = PM.set_index("experiment_id")
    ctx.figure(p, "fig11_participant_comparison", "Participant F1 matched và end-to-end", "So sánh chất lượng participant",
               f"B06 dẫn đầu cả hai (matched {pm.matched_f1['B06']:.2f}, e2e {pm.e2e_f1['B06']:.2f}); end-to-end thấp hơn nhiều vì bị kéo theo bởi lỗi phát hiện sự kiện.", NB)
    """),
    md("""
    ### RQ3: B01 (zero-shot) so với B04 (zero-shot + candidate COMPANY của A06)

    So sánh tên sau khi chuẩn hoá bằng `normalize_name` của evaluator, ở mức bài: tập participant tham chiếu, tập
    candidate và tập tên mà hệ thống chọn. Bảng chỉ ghi kích thước các tập, không ghi tên.
    """),
    code("""
    from se363_experiment_b import data as data_mod
    cand = data_mod.read_asset(data_mod.NER_CANDIDATES, ctx.root)
    CT = participants.candidate_table(S, ctx.ds, cand)
    CS = participants.candidate_summary(CT)
    ctx.table(CT, "b01_b04_candidate_article_table", show=False)
    ctx.table(CS.set_index("experiment_id").T.reset_index().rename(columns={"index": "measure"}), "b01_b04_candidate_summary")
    """),
    code("""
    cs = CS.set_index("experiment_id")
    parts = ["candidate_correct_chosen", "candidate_correct_not_chosen", "candidate_wrong_chosen", "chosen_outside_candidates_wrong"]
    s = CT.groupby("experiment_id")[parts].sum().reset_index()
    s.columns = ["experiment_id", "đúng, có trong candidate, được chọn", "đúng, có trong candidate, KHÔNG chọn",
                 "sai, có trong candidate, được chọn", "sai, ngoài candidate, được chọn"]
    p = F.stacked(s, list(s.columns[1:]), [F.PAIR["f1"], "#8a8a8a", F.PALETTE[7], F.PALETTE[3]], ctx.fig_dir,
                  "fig12_b01_vs_b04_participants", "B01 và B04: participant chọn so với candidate A06 (mức bài, Dev)", "số tên (mức bài)",
                  horizontal=True, figsize=(10, 3.2))
    ctx.figure(p, "fig12_b01_vs_b04_participants", "Phân rã participant B01/B04 theo candidate", "Trả lời RQ3",
               f"Candidate A06 bao phủ {cs.candidate_coverage_of_reference['B04']:.1%} participant tham chiếu nhưng chỉ "
               f"{cs.candidate_precision_vs_reference['B04']:.1%} candidate là participant. B04 chọn {cs.share_of_chosen_in_candidates['B04']:.0%} tên từ candidate; "
               f"recall participant mức bài {cs.chosen_recall_article_level['B01']:.2f} → {cs.chosen_recall_article_level['B04']:.2f}, precision "
               f"{cs.chosen_precision_article_level['B01']:.2f} → {cs.chosen_precision_article_level['B04']:.2f}.", NB)
    """),
    code("""
    t = compare.metrics_table(S).set_index("experiment_id")
    a1, a4 = pd.DataFrame(S["B01"].article_rows).set_index("article_id"), pd.DataFrame(S["B04"].article_rows).set_index("article_id")
    rl = events.label_counts(R, events.REF_LABELS).loc[["B01", "B04"]]; pl = events.label_counts(P, events.PRED_LABELS).loc[["B01", "B04"]]
    why = pd.DataFrame({
        "typed_f1": t.typed_f1[["B01", "B04"]], "detect_f1": t.detect_f1[["B01", "B04"]],
        "matched_event_type_accuracy": t.matched_event_type_accuracy[["B01", "B04"]],
        "part_matched_f1": t.part_matched_f1[["B01", "B04"]], "part_e2e_f1": t.part_e2e_f1[["B01", "B04"]],
        "predicted_events": [int(a1.predicted_events.sum()), int(a4.predicted_events.sum())],
        "fn_missing": rl.missing, "fn_wrong_type": rl.wrong_type, "fn_invalid_output": rl.invalid_output,
        "fp_spurious": pl.spurious, "articles_failed": t.articles_failed[["B01", "B04"]]})
    ctx.table(why.reset_index(), "b01_vs_b04_why")
    pb = stats.paired_bootstrap(S["B04"].article_rows, S["B01"].article_rows, ev.bootstrap_resamples, ev.bootstrap_seed)
    md(f"Typed F1 B04 − B01 = {pb['difference']:+.3f}, CI95 paired [{pb['ci95'][0]:+.3f}; {pb['ci95'][1]:+.3f}]: "
       + ("CI có chứa 0, nên chênh lệch typed F1 **không tách được khỏi nhiễu mẫu Dev**." if pb['ci95'][0] <= 0 <= pb['ci95'][1] else "CI không chứa 0.")
       + f" B04 có {int(why.fn_missing['B04'])} FN missing (B01: {int(why.fn_missing['B01'])}) và {int(why.fn_invalid_output['B04'])} sự kiện thuộc bài output lỗi; "
       "theo các bảng trên, candidate làm thay đổi việc chọn participant nhiều hơn là việc phát hiện sự kiện.")
    """),
    md("""
    ## B. Evidence

    - Grounding là tỷ lệ excerpt dự đoán tìm thấy nguyên văn trong bài: exact, hoặc sau khi chuẩn hoá
      (khoảng trắng/NFC, chữ thường).
    - Evidence token F1 tính trên các cặp detection-matched.
    """),
    code("""
    G = evidence.grounding_table(S)
    ctx.table(G, "evidence_grounding")
    g = G.dropna(subset=["exact_grounding_rate"]).copy()
    g["exact"] = g.exact_grounding_rate; g["normalized only"] = g.normalized_grounding_rate; g["ungrounded"] = g.ungrounded_rate
    p = F.stacked(g, ["exact", "normalized only", "ungrounded"], [F.PAIR["f1"], F.PALETTE[0], F.PALETTE[7]], ctx.fig_dir,
                  "fig13_evidence_grounding", "Grounding của evidence dự đoán (tỷ lệ excerpt)", "tỷ lệ excerpt")
    gg = G.set_index("experiment_id")
    ctx.figure(p, "fig13_evidence_grounding", "Exact / normalized / ungrounded theo hệ thống", "So sánh độ trung thực của evidence",
               f"B06 grounding exact {gg.exact_grounding_rate['B06']:.1%}; các hệ thống prompting {gg.exact_grounding_rate[['B01','B02','B03','B04','B07']].min():.1%}–"
               f"{gg.exact_grounding_rate[['B01','B02','B03','B04','B07']].max():.1%}; B05-R {gg.exact_grounding_rate['B05R']:.1%} (normaliser của tokenizer ViT5).", NB)
    """),
    code("""
    LEN = evidence.excerpt_lengths(S, ctx.ds)
    LS = evidence.length_summary(LEN)
    ctx.table(LS, "evidence_length_summary")
    em = events.label_counts(R, events.REF_LABELS)[["evidence_mismatch", "total"]]
    em["share_of_fn"] = (em.evidence_mismatch / (em.total - events.label_counts(R, events.REF_LABELS).correct)).round(3)
    ctx.table(em.reset_index(), "evidence_mismatch_share")
    md("**Hạn chế của evaluator.** Một sự kiện chỉ được match khi evidence chồng lấn ít nhất 50% với excerpt tham chiếu. "
       "Một đoạn khác trong bài cũng có thể hỗ trợ đúng sự kiện đó nhưng vẫn bị tính là FN + FP. Nhãn "
       "`evidence_mismatch` cho biết số trường hợp model sinh đúng loại sự kiện trong bài nhưng evidence không khớp. "
       "Đây là cận trên của số lỗi có thể do chọn đoạn khác, không phải bằng chứng rằng model đúng; notebook 04 "
       "đọc trực tiếp một số trường hợp. Evaluator, reference và prediction đều không bị thay đổi.")
    """),
    md("""
    ## C. B05 và B05-R

    Nguyên nhân thất bại của B05 đã được kiểm chứng trên artifact (`B05R_vit5_sft_repair/_diagnostics_20261228/`): 22
    hàng embedding mới được khởi tạo giống hệt nhau, cộng với weight tying, khiến `{` không bao giờ được sinh ra. Phần
    dưới đây dùng output đã lưu để đo tác động của bản sửa.
    """),
    code("""
    from se363_nlp_core.io import iter_jsonl
    diag = json.loads((ctx.root / "experiments/outputs/experiment_b/B05R_vit5_sft_repair/_diagnostics_20261228/rca_b05_artifact.json").read_text())
    rows = []
    for e in ("B05", "B05R"):
        s = S[e]
        raw = list(iter_jsonl(s.run_dir / f"predictions/{s.variant}_dev_raw_outputs.jsonl"))
        st = pd.Series([p["status"] for p in s.predictions.values()]).value_counts()
        rows.append({"experiment_id": e, "variant": s.variant, "articles": len(s.predictions), "status_ok": int(st.get("ok", 0)),
                     "status_partial": int(st.get("partial", 0)), "status_failed": int(st.get("failed", 0)),
                     "finish_length": sum(r["finish_reason"] == "length" for r in raw),
                     "raw_starts_with_brace": sum(r["raw_text"].lstrip().startswith("{") for r in raw),
                     "truncated_median_events_opened": float(np.median([r["raw_text"].count('"event_type"') for r in raw if r["finish_reason"] == "length"])) if any(r["finish_reason"] == "length" for r in raw) else None,
                     "truncated_median_reference_events": float(np.median([len(ctx.ds.references[r["article_id"]].events) for r in raw if r["finish_reason"] == "length"])) if any(r["finish_reason"] == "length" for r in raw) else None,
                     "typed_f1": s.metrics["typed_event_micro"]["f1"],
                     "part_matched_f1": s.metrics["participants_on_detection_matches"]["f1"],
                     "evidence_token_f1": s.metrics["evidence_tokens_on_detection_matches"]["f1"],
                     "exact_grounding": s.metrics.get("exact_verbatim_grounding_rate")})
    BR = pd.DataFrame(rows); ctx.table(BR, "b05_b05r_generation")
    tf = diag["teacher_forced"]
    md(f"Chẩn đoán teacher forcing trên artifact B05 (16 bài inner-val): đúng {tf['acc_on_other_tokens']:.1%} ở token thường, "
       f"{tf['acc_on_added_tokens']:.0%} ở {tf['n_added']} vị trí token mới. Khoảng cách trung bình giữa các hàng mới sau train là "
       f"{diag['trained']['new_rows_pairwise_dist']:.3f}. B05-R: {int(BR.raw_starts_with_brace[1])}/{int(BR.articles[1])} output bắt đầu bằng `{{`; "
       f"{int(BR.status_failed[1])} bài lỗi, trong đó {int(BR.finish_length[1])} bài chạm max_new_tokens. Ở các bài bị cắt, output mở trung vị "
       f"{BR.truncated_median_events_opened[1]:.0f} khối `event_type`, trong khi trung vị số sự kiện tham chiếu là {BR.truncated_median_reference_events[1]:.0f}: "
       "nguyên nhân bị cắt là **sinh thừa sự kiện liên tục**, không chỉ do evidence dài. "
       "**Vấn đề còn lại:** output dài bị cắt, participant end-to-end thấp, grounding thấp hơn B06.")
    """),
    code("""
    ctx.run.write_json("metrics/participant_evidence.json", {
        "participants": PM.to_dict(orient="records"), "b01_b04_candidates": CS.to_dict(orient="records"),
        "b01_vs_b04": why.reset_index().to_dict(orient="records"), "b04_minus_b01_paired": pb,
        "grounding": G.to_dict(orient="records"), "evidence_lengths": LS.to_dict(orient="records"),
        "b05_b05r": BR.to_dict(orient="records")})
    md("Đã ghi `metrics/participant_evidence.json`.")
    """),
]


# ------------------------------------------------------------------------------------------------ 04
nb04 = [
    md("""
    # 04 — Qualitative error analysis (Dev) — **CHỈ LƯU LOCAL**

    Notebook này in văn bản bài báo, evidence và participant. Bản đã chạy được lưu vào `notebooks/local/`, còn bảng
    case study có văn bản được lưu vào `reviews/local/`. Cả hai đều bị git-ignore và không được đưa lên GitHub public.
    Bản không có văn bản là `reviews/case_ids.csv` (chỉ id, nhóm, nhãn).

    **Quy tắc chọn mẫu (tái lập được, không chọn theo kết quả mong muốn).**
    - Mỗi nhóm có một điều kiện máy tính được, xác định trước.
    - Trong mỗi nhóm, các bài được xếp theo `sha256(nhóm|article_id)` và lấy 2 bài đầu.
    - Một bài đã được chọn ở nhóm trước thì bị bỏ qua ở nhóm sau.

    **Ba lớp thông tin luôn được tách riêng:**
    1. Lỗi do evaluator xác định tự động (nhãn ở notebook 02).
    2. Nhận xét định tính khi đọc bài: file `reviews/local/qualitative_notes.json`, do Claude viết sau khi đọc từng case.
    3. Giả thuyết chưa kiểm chứng, kèm mức độ chắc chắn.
    """),
    md(COMMON_NOTE),
    code(SETUP.format(nb="04_qualitative_error_analysis")),
    code("""
    import hashlib
    from se363_experiment_b import data as data_mod
    from se363_nlp_core.io import iter_jsonl
    cand = data_mod.read_asset(data_mod.NER_CANDIDATES, ctx.root)
    CT = participants.candidate_table(S, ctx.ds, cand).set_index(["experiment_id", "article_id"])
    art = {e: pd.DataFrame(S[e].article_rows).set_index("article_id") for e in S}
    b07d = {r["article_id"]: r for r in iter_jsonl(S["B07"].run_dir / "metrics/dev_b07_pass1_diagnostics.jsonl")}
    def ref_ids(e, label=None, cond=None):
        r = R[R.experiment_id == e]
        if label: r = r[r.label == label]
        if cond is not None: r = r[cond(r)]
        return set(r.article_id)
    allmiss = R.groupby("event_id").typed_match.any(); allmiss = set(R[R.event_id.isin(allmiss[~allmiss].index)].article_id)
    same_type_elsewhere = P[(P.label == "evidence_mismatch")].groupby("article_id").experiment_id.nunique()
    CATEGORIES = [
        ("multi_event_b06_fn", "Bài ≥3 sự kiện, B06 bỏ sót", ref_ids("B06", cond=lambda r: (r.event_count_bin == ">=3") & ~r.typed_match)),
        ("long_article_b06_fn", "Bài dài nhất (≥4.736 ký tự), B06 bỏ sót", ref_ids("B06", cond=lambda r: (r.length_bin == ">=4736") & ~r.typed_match)),
        ("b06_missing", "B06 không sinh sự kiện (missing)", ref_ids("B06", "missing")),
        ("confusable_type", "B06 sai event type", ref_ids("B06", "wrong_type")),
        ("b04_candidate_not_chosen", "B04 có candidate đúng nhưng không chọn", {a for (e, a), v in CT.iterrows() if e == "B04" and v.candidate_correct_not_chosen > 0}),
        ("b02_overgeneration", "B02 sinh thừa (≥2 spurious)", set(P[(P.experiment_id == "B02") & (P.label == "spurious")].groupby("article_id").size().loc[lambda s: s >= 2].index)),
        ("b03_better_than_b01", "B03 có nhiều TP hơn B01", {a for a in art["B03"].index if art["B03"].typed_tp[a] > art["B01"].typed_tp[a]}),
        ("b07_decomposition_failed", "B07 pass 1 lỗi hoặc B07 ít TP hơn B01", {a for a in art["B07"].index if (not b07d.get(a, {}).get("pass1_ok", True)) or art["B07"].typed_tp[a] < art["B01"].typed_tp[a]}),
        ("evidence_mismatch", "B06 lệch evidence (cùng loại, evidence < ngưỡng)", ref_ids("B06", "evidence_mismatch")),
        ("possible_reference_ambiguity", "Không hệ thống nào khớp, ≥3 hệ thống sinh cùng loại ở đoạn khác", allmiss & set(same_type_elsewhere[same_type_elsewhere >= 3].index)),
        ("zero_event_fp", "Bài 0 sự kiện, B06 vẫn sinh", {a for a in art["B06"].index if art["B06"].reference_events[a] == 0 and art["B06"].predicted_events[a] > 0}),
        ("b05r_failure", "B05-R output lỗi", {a for a, p in S["B05R"].predictions.items() if p["status"] == "failed"}),
    ]
    picked, rows = set(), []
    for key, desc, pool in CATEGORIES:
        order = sorted(pool, key=lambda a: hashlib.sha256(f"{key}|{a}".encode()).hexdigest())
        take = [a for a in order if a not in picked][:2]
        picked |= set(take)
        rows += [{"category": key, "description": desc, "pool_size": len(pool), "article_id": a} for a in take]
    CASES = pd.DataFrame(rows)
    ctx.table(CASES[["category", "description", "pool_size", "article_id"]], "case_selection", show=False)
    display(CASES.groupby(["category", "description"]).agg(pool_size=("pool_size", "first"), selected=("article_id", "size")))
    """),
    code("""
    def summarize(aid):
        a = ctx.ds.articles[aid]
        out = {"article_id": aid, "source": a.source, "content_chars": len(a.clean_content),
               "reference_events": len(ctx.ds.references[aid].events)}
        for e in ("B01", "B03", "B04", "B06", "B07", "B05R"):
            r = art[e].loc[aid]; out[f"{e}_tp_fp_fn"] = f"{int(r.typed_tp)}/{int(r.typed_fp)}/{int(r.typed_fn)}"
        rl = R[(R.article_id == aid) & (R.experiment_id == "B06")]
        out["B06_reference_labels"] = ", ".join(f"{t}:{l}" for t, l in zip(rl.event_type, rl.label))
        pl = P[(P.article_id == aid) & (P.experiment_id == "B06")]
        out["B06_prediction_labels"] = ", ".join(f"{t}:{l}" for t, l in zip(pl.event_type, pl.label))
        return out
    IDX = CASES.merge(pd.DataFrame([summarize(a) for a in CASES.article_id]), on="article_id")
    run_rev = ctx.run.dir / "reviews"
    IDX.to_csv(run_rev / "case_ids.csv", index=False)          # no article text: ids, counts, labels
    display(IDX)
    """),
    md("""
    ## Case study (văn bản đầy đủ, chỉ lưu local)

    Với mỗi case, notebook in ra: tiêu đề, độ dài, sự kiện tham chiếu (loại, participant, evidence), dự đoán của B06 và
    của hệ thống liên quan đến nhóm, nhãn lỗi tự động, và cuối cùng là nhận xét định tính, nếu đã có.
    """),
    code("""
    notes_path = run_rev / "local/qualitative_notes.json"
    shared = ctx.root / "experiments/outputs/error_analysis/experiment_b/_local_reviews/qualitative_notes.json"
    NOTES = json.loads((notes_path if notes_path.exists() else shared).read_text()) if (notes_path.exists() or shared.exists()) else {}
    FOCUS = {"b04_candidate_not_chosen": "B04", "b02_overgeneration": "B02", "b03_better_than_b01": "B03", "b07_decomposition_failed": "B07",
             "b05r_failure": "B05R"}
    full = []
    for _, c in CASES.iterrows():
        aid = c.article_id; a = ctx.ds.articles[aid]; focus = FOCUS.get(c.category, "B06")
        refs = [{"type": e.event_type, "participants": list(e.participants), "evidence": list(e.evidence)} for e in ctx.ds.references[aid].events]
        def pr(e):
            p = S[e].predictions.get(aid) or {}
            return [{"type": x["event_type"], "participants": x["participants"], "evidence": x["evidence"]} for x in p.get("events", [])] if p.get("status") != "failed" else "OUTPUT FAILED"
        note = NOTES.get(f"{c.category}|{aid}", {})
        full.append({"category": c.category, "article_id": aid, "title": a.title, "content_chars": len(a.clean_content),
                     "reference": refs, "B06": pr("B06"), focus: pr(focus), "auto_labels_B06": IDX.set_index("article_id").B06_reference_labels[aid],
                     "qualitative_note": note.get("note"), "likely_cause": note.get("cause"), "improvement": note.get("improvement"),
                     "confidence": note.get("confidence"), "reference_concern": note.get("reference_concern")})
        md(f"### {c.category} · `{aid[:12]}…` · {len(a.clean_content)} ký tự\\n**{a.title}**")
        print(json.dumps({"reference": refs, "B06": pr("B06"), **({focus: pr(focus)} if focus != "B06" else {})}, ensure_ascii=False, indent=1)[:3500])
        if note:
            md(f"*Nhận xét (đọc bài):* {note['note']}  \\n*Nguyên nhân khả dĩ (giả thuyết):* {note['cause']}  \\n"
               f"*Hướng cải thiện:* {note['improvement']}  \\n*Mức độ chắc chắn:* {note['confidence']}"
               + (f"  \\n*Lưu ý về reference:* {note['reference_concern']}" if note.get("reference_concern") else ""))
    (run_rev / "local").mkdir(exist_ok=True)
    (run_rev / "local/case_studies.json").write_text(json.dumps(full, ensure_ascii=False, indent=1))
    md(f"{len(full)} case; {sum(1 for f in full if f['qualitative_note'])} case có nhận xét định tính.")
    """),
    code("""
    if NOTES:
        NT = pd.DataFrame([{"key": k, **v} for k, v in NOTES.items()])
        NT["category"] = NT.key.str.split("|").str[0]
        pat = NT.groupby("cause_code").size().sort_values(ascending=False).rename("cases").reset_index() if "cause_code" in NT else pd.DataFrame()
        display(pat)
        ctx.table(pat, "qualitative_cause_codes", show=False)          # codes only, no text
        conf = NT.groupby("confidence").size().rename("cases").reset_index(); display(conf)
        ctx.table(conf, "qualitative_confidence", show=False)
        refc = int(NT.reference_concern.notna().sum()) if "reference_concern" in NT else 0
        md(f"{refc} case có dấu hiệu reference không rõ ràng; nhãn tham chiếu **không bị sửa**.")
    else:
        md("Chưa có file nhận xét định tính: notebook chỉ có lớp lỗi tự động.")
    """),
]


# ------------------------------------------------------------------------------------------------ 05
nb05 = [
    md("""
    # 05 — Improvement hypotheses: có nên chạy B08 và B09?

    Notebook dựa trên các bảng của notebook 02 và 03, cùng mức trùng lặp TP giữa các hệ thống. Mục đích là quyết định
    có bổ sung hai thực nghiệm sau hay không:
    - **B08:** trích xuất theo chunk, dùng lại checkpoint QLoRA của B06, không train lại.
    - **B09:** multi-pass để tìm lại các sự kiện bị bỏ sót.

    **Tiêu chí quyết định được ghi rõ trong code.** Lưu ý minh bạch: các tiêu chí và ngưỡng được viết *sau* khi người
    phân tích đã xem số liệu khám phá trên Dev (notebook 02). Vì vậy đây là quy tắc ra quyết định công khai, **không phải
    pre-registration**. Đây là phân tích chẩn đoán trên Dev và dùng reference; nó không phải là performance của B08
    hay B09. Bất kỳ kết quả nào của B08/B09 về sau cũng phải được đánh giá lại theo đúng giao thức của Experiment B.
    """),
    md(COMMON_NOTE),
    code(SETUP.format(nb="05_improvement_hypotheses")),
    md("""
    ## A. Mức trùng lặp TP giữa các hệ thống

    Mỗi sự kiện tham chiếu có một `event_id` duy nhất, và mỗi hệ thống được match với cùng các `event_id` đó theo cùng
    giao thức. Vì vậy một sự kiện chỉ được đếm một lần cho mỗi hệ thống. B05 bị loại khỏi phần này (không có TP).
    """),
    code("""
    sel = ["B00", "B01", "B02", "B03", "B04", "B07", "B05R", "B06"]
    M = overlap.tp_matrix(R, sel)
    OS = overlap.overlap_summary(M); US = overlap.unique_shared(M)
    REC = overlap.recoverable(M, "B06", ["B03", "B07", "B01", "B02", "B04", "B00", "B05R"])
    J = overlap.pairwise_jaccard(M)
    ctx.table(US, "overlap_unique_shared"); ctx.table(REC, "b06_fn_recoverable_by_others"); ctx.table(J.reset_index(), "overlap_tp_jaccard", show=False)
    md(f"{OS['reference_events']} sự kiện tham chiếu: {OS['found_by_none']} không hệ thống nào tìm thấy, {OS['found_by_all']} được tất cả tìm thấy, "
       f"{OS['found_by_exactly_one']} chỉ một hệ thống tìm thấy. Hợp các TP (oracle, chỉ để chẩn đoán) đạt recall {OS['oracle_union_recall']:.2f} "
       f"so với {M['B06'].mean():.2f} của B06.")
    """),
    code("""
    k = M.sum(axis=1).value_counts().reindex(range(0, len(sel) + 1), fill_value=0)
    F.setup(); fig, axes = plt.subplots(1, 2, figsize=(12, 4.2), gridspec_kw={"width_ratios": [1, 1.25]})
    bars = axes[0].bar(k.index, k.values, 0.7, color=F.PALETTE[0])
    for b in bars:
        axes[0].annotate(str(int(b.get_height())), (b.get_x() + b.get_width() / 2, b.get_height()), xytext=(0, 2), textcoords="offset points", ha="center", fontsize=7)
    axes[0].set_xlabel("số hệ thống tìm thấy sự kiện (trên 8)"); axes[0].set_ylabel("số sự kiện tham chiếu"); axes[0].set_title("Mỗi sự kiện được bao nhiêu hệ thống tìm thấy")
    im = axes[1].imshow(J.to_numpy(dtype=float), cmap=F.SEQ, vmin=0, vmax=1); axes[1].grid(False)
    axes[1].set_xticks(range(len(sel)), sel, rotation=30); axes[1].set_yticks(range(len(sel)), sel)
    for i in range(len(sel)):
        for j in range(len(sel)):
            axes[1].text(j, i, f"{J.iloc[i, j]:.2f}", ha="center", va="center", fontsize=6, color="white" if J.iloc[i, j] > 0.6 else F.TEXT)
    axes[1].set_title("Jaccard của tập TP giữa hai hệ thống"); fig.colorbar(im, ax=axes[1], fraction=0.04)
    fig.suptitle("Trùng lặp TP giữa các hệ thống (Dev, 159 sự kiện tham chiếu)")
    p = F.save(fig, ctx.fig_dir, "fig17_cross_model_overlap", pd.DataFrame({"found_by_k_systems": k.index, "reference_events": k.values}))
    any_rec = REC.iloc[-1]
    ctx.figure(p, "fig17_cross_model_overlap", "Phân phối số hệ thống tìm thấy mỗi sự kiện + Jaccard TP", "Đánh giá tính bổ sung giữa các model",
               f"{int(any_rec.recovered)}/{int(any_rec.anchor_fn)} FN của B06 được ít nhất một hệ thống khác tìm thấy ({any_rec.share_of_anchor_fn:.0%}); "
               f"riêng B03 {int(REC.set_index('recovered_by').recovered['B03'])}, B07 {int(REC.set_index('recovered_by').recovered['B07'])}.", NB)
    """),
    md("""
    ## B. Giả thuyết B08: chunking (dùng lại checkpoint B06)

    **Tiêu chí ủng hộ.** B08 chỉ đáng chạy khi B06 có dấu hiệu suy giảm theo độ dài hoặc vị trí, độc lập
    với hiệu ứng "sự kiện phụ":
    1. Recall của B06 ở bin dài nhất thấp hơn bin ngắn nhất ít nhất 0,10.
    2. **Trong số các sự kiện đầu tiên của bài**, recall khi evidence nằm ở giữa hoặc cuối thấp hơn khi ở đầu bài ít
       nhất 0,10. Điều kiện này loại trừ hiệu ứng sự kiện phụ.
    3. Ít nhất 25% số FN của B06 nằm ở bài dài nhất.

    Nếu cả 3 tiêu chí đều đạt thì kết luận là Run. Nếu đạt 1 hoặc 2 thì Defer, kèm điều kiện. Nếu không đạt tiêu chí
    nào thì Reject.
    """),
    code("""
    r6 = R[R.experiment_id == "B06"]
    LB = events.by_group({"B06": S["B06"]}, "length_bin").set_index("length_bin")
    first = r6[r6.position_rank == 0]
    pf = events.recall_by(first, "position").set_index("position")
    later_first = first[first.position.isin(["middle", "end"])]
    c1 = LB.recall["<3021"] - LB.recall[">=4736"]
    c2 = (pf.recall.get("start", np.nan) - (later_first.typed_match.mean() if len(later_first) else np.nan))
    fn6 = r6[~r6.typed_match]; c3 = (fn6.length_bin == ">=4736").mean()
    b08 = pd.DataFrame([
        {"criterion": "1. recall ngắn − dài", "value": round(c1, 3), "threshold": 0.10, "met": c1 >= 0.10, "support": f"{int(LB.articles['<3021'])}/{int(LB.articles['>=4736'])} bài"},
        {"criterion": "2. sự kiện đầu tiên: recall đầu bài − giữa/cuối", "value": round(c2, 3), "threshold": 0.10, "met": bool(c2 >= 0.10),
         "support": f"{int(pf.support.get('start', 0))} vs {len(later_first)} sự kiện"},
        {"criterion": "3. tỷ lệ FN ở bài dài nhất", "value": round(c3, 3), "threshold": 0.25, "met": c3 >= 0.25, "support": f"{len(fn6)} FN"}])
    ctx.table(b08, "hypothesis_b08_criteria")
    n_chunks = pd.Series([p.get("n_chunks") for p in S["B06"].predictions.values()]).value_counts()
    md(f"B06 sinh trên toàn văn (cửa sổ đủ dài): phân phối `n_chunks` của prediction là {n_chunks.to_dict()}. "
       f"Recall theo độ dài: {LB.recall['<3021']:.2f} / {LB.recall['[3021,4736)']:.2f} / {LB.recall['>=4736']:.2f}. "
       f"Với sự kiện đầu tiên của bài: {pf.recall.get('start', float('nan')):.2f} khi ở đầu bài (n={int(pf.support.get('start', 0))}), "
       f"{later_first.typed_match.mean():.2f} khi ở giữa/cuối (n={len(later_first)}): mẫu nhỏ, chỉ mang tính mô tả.")
    strat = r6.assign(events_in_article=np.where(r6.event_count_bin == "[1,2)", "1 sự kiện", "≥2 sự kiện"),
                      order=np.where(r6.position_rank == 0, "sự kiện đầu tiên", "sự kiện thứ 2+"))
    ST = pd.concat([strat.groupby(["events_in_article", "length_bin"]).typed_match.agg(recall="mean", support="size").reset_index()
                    .rename(columns={"events_in_article": "stratum"}),
                    strat.groupby(["order", "length_bin"]).typed_match.agg(recall="mean", support="size").reset_index()
                    .rename(columns={"order": "stratum"})])
    ST["recall"] = ST.recall.round(3)
    ctx.table(ST, "b06_recall_length_stratified")
    xt = pd.crosstab(r6.length_bin, r6.event_count_bin)
    ctx.table(xt.reset_index(), "b06_length_by_event_count_crosstab")
    s1 = ST[(ST.stratum == "1 sự kiện")].set_index("length_bin"); s2 = ST[(ST.stratum == "sự kiện thứ 2+")].set_index("length_bin")
    md("**Kiểm tra nhiễu.** Bài dài có thể có nhiều sự kiện hơn, và khi đó hiệu ứng độ dài thực chất là hiệu ứng đa sự kiện. "
       f"Bảng chéo cho thấy bin dài nhất có {int(xt.loc['>=4736', '>=3'])} sự kiện thuộc bài ≥3 sự kiện, so với {int(xt.loc['<3021', '>=3'])} ở bin ngắn nhất: "
       "bài dài **không** nhiều sự kiện hơn. Trong các bài chỉ có 1 sự kiện, recall của B06 là "
       f"{s1.recall['<3021']:.2f} (ngắn, n={int(s1.support['<3021'])}) / {s1.recall['[3021,4736)']:.2f} (vừa, n={int(s1.support['[3021,4736)'])}) / "
       f"{s1.recall['>=4736']:.2f} (dài, n={int(s1.support['>=4736'])}): không đơn điệu, mẫu nhỏ. Với sự kiện thứ 2 trở đi, recall là "
       f"{s2.recall['<3021']:.2f} / {s2.recall['[3021,4736)']:.2f} / {s2.recall['>=4736']:.2f} (n={int(s2.support['>=4736'])} ở bin dài): "
       "điểm yếu tập trung ở **sự kiện phụ trong bài dài**, nơi giả thuyết B08 và B09 chồng lấn nhau. Ngoài ra, B06 đã đọc toàn văn trong "
       f"{int(n_chunks.get(1, 0))}/115 bài (chunk 3.000 token của B0), nên sự kiện ở cuối bài **không** bị mất vì input bị cắt. B08 vì vậy kiểm định "
       "giả thuyết 'cửa sổ ngắn hơn giúp model chú ý tốt hơn'. Đây là đầu vào ngoài phân phối train của B06 (B06 được train trên toàn văn).")
    met08 = int(b08.met.sum()); D08 = "Run" if met08 == 3 else ("Defer" if met08 >= 1 else "Reject")
    """),
    md("""
    ## C. Giả thuyết B09: multi-pass tìm lại sự kiện bị bỏ sót

    **Tiêu chí ủng hộ:**
    1. B06 sinh thiếu sự kiện: `count_bias` < −0,5 ở các bài ≥ 2 sự kiện.
    2. Ít nhất 50% số FN của B06 có nhãn `missing`, tức sự kiện không được sinh ra, khác với sai loại hay lệch evidence.
    3. Ít nhất 30% số FN của B06 được ít nhất một hệ thống khác tìm thấy, cho thấy sự kiện có thể tìm được từ input.
    4. Precision của B06 ≥ 0,6, nghĩa là còn dư địa để đánh đổi một phần precision lấy recall.

    Rủi ro được đo trực tiếp: các hệ thống tìm lại được FN đó tạo bao nhiêu FP trên cùng các bài.
    """),
    code("""
    EC = events.by_group({"B06": S["B06"]}, "event_count_bin").set_index("event_count_bin")
    multi = pd.DataFrame(S["B06"].article_rows); multi = multi[multi.reference_events >= 2]
    bias = float((multi.predicted_events - multi.reference_events).mean())
    share_missing = float((fn6.label == "missing").mean())
    share_rec = float(REC.iloc[-1].share_of_anchor_fn)
    prec = S["B06"].metrics["typed_event_micro"]["precision"]
    b09 = pd.DataFrame([
        {"criterion": "1. count_bias bài ≥2 sự kiện", "value": round(bias, 3), "threshold": -0.5, "met": bias < -0.5, "support": f"{len(multi)} bài"},
        {"criterion": "2. tỷ lệ FN là missing", "value": round(share_missing, 3), "threshold": 0.5, "met": share_missing >= 0.5, "support": f"{len(fn6)} FN"},
        {"criterion": "3. tỷ lệ FN tìm lại được bởi hệ thống khác", "value": round(share_rec, 3), "threshold": 0.3, "met": share_rec >= 0.3, "support": f"{len(fn6)} FN"},
        {"criterion": "4. precision B06", "value": prec, "threshold": 0.6, "met": prec >= 0.6, "support": f"{S['B06'].metrics['typed_event_micro']['tp'] + S['B06'].metrics['typed_event_micro']['fp']} dự đoán"}])
    ctx.table(b09, "hypothesis_b09_criteria")
    fn_types = fn6.groupby(["event_type", "label"]).size().unstack(fill_value=0)
    ctx.table(fn_types.reset_index(), "b06_fn_by_type_and_label")
    fn_ids = set(fn6[fn6.label == "missing"].event_id)
    risk = []
    for o in ("B03", "B07", "B01"):
        found = set(R[(R.experiment_id == o) & R.typed_match & R.event_id.isin(fn_ids)].event_id)
        arts = {e.split("#")[0] for e in found}
        fp_same = int(((P.experiment_id == o) & P.article_id.isin(arts) & ~P.typed_match).sum())
        risk.append({"other": o, "b06_missing_fn_recovered": len(found), "articles": len(arts), "other_fp_in_those_articles": fp_same})
    RISK = pd.DataFrame(risk); ctx.table(RISK, "b09_precision_risk")
    md("Bảng rủi ro (chẩn đoán, dùng reference): trên chính các bài mà hệ thống khác tìm lại được FN missing của B06, hệ thống đó cũng sinh "
       + "; ".join(f"{r.other}: {r.b06_missing_fn_recovered} TP tìm lại kèm {r.other_fp_in_those_articles} FP" for r in RISK.itertuples())
       + ". Nếu chỉ hợp output thì FP sẽ đi kèm, có hệ thống còn nhiều hơn số TP tìm lại. Vì vậy một pass phục hồi cần chỉ thêm sự kiện "
       "có evidence grounded và có bước kiểm chứng, chứ không thể hợp output một cách mù quáng.")
    met09 = int(b09.met.sum()); D09 = "Run" if met09 == 4 else ("Defer" if met09 >= 2 else "Reject")
    """),
    md("""
    ## D. Đề xuất (quyết định được tính từ các tiêu chí ở trên)
    """),
    code("""
    t = compare.metrics_table(S).set_index("experiment_id")
    proposals = pd.DataFrame([
        {"id": "B08", "problem": "Recall của B06 giảm ở bài dài / sự kiện nằm sâu trong bài",
         "evidence": "; ".join(f"{r.criterion}={r.value} ({'đạt' if r.met else 'không đạt'})" for r in b08.itertuples()),
         "hypothesis": "Chia bài thành chunk, chạy B06 trên từng chunk, sau đó gộp và khử trùng lặp, sẽ tăng recall của sự kiện ở giữa/cuối bài",
         "method": "Checkpoint B06 refit, chunk 2.048 token chồng lấn 128 (cơ chế chunk của B0), gộp theo evidence",
         "baseline": "B06 refit (cùng checkpoint, toàn văn)", "primary_metric": "typed micro F1; phụ: recall theo bin độ dài/vị trí, duplicate FP",
         "cost": "Chỉ inference: khoảng 2–3 lần số request của B06 trên Dev (thời gian sinh Dev của B06 là {:.0f} giây), cộng setup một GPU".format(compare.efficiency(S, ctx.root).set_index("experiment_id").dev_generation_seconds["B06"]),
         "risks": "Mất ngữ cảnh giữa các chunk (participant/coreference), sinh trùng sự kiện, precision giảm; B06 chưa từng thấy đoạn trích ngắn khi train",
         "target_fn": int((fn6.length_bin == ">=4736").sum()), "decision": D08},
        {"id": "B09", "problem": "B06 bỏ sót sự kiện phụ, sinh thiếu ở bài nhiều sự kiện",
         "evidence": "; ".join(f"{r.criterion}={r.value} ({'đạt' if r.met else 'không đạt'})" for r in b09.itertuples()),
         "hypothesis": "Pass 2 hỏi B06 'còn sự kiện nào khác ngoài các sự kiện đã liệt kê?' (giữ nguyên các sự kiện của pass 1) sẽ tăng recall mà precision giảm ít",
         "method": "Checkpoint B06, prompt pass 2 có danh sách sự kiện của pass 1, chỉ thêm sự kiện có evidence grounded và không trùng",
         "baseline": "B06 refit (1 pass)", "primary_metric": "typed micro F1; phụ: recall bài ≥2 sự kiện, precision, zero-event FP rate",
         "cost": "Chỉ inference: khoảng 2 lần thời gian sinh của B06, không train",
         "risks": "FP tăng (B06 chưa được train cho pass 2), lặp lại sự kiện, prompt pass 2 lệch khỏi phân phối SFT",
         "target_fn": int((fn6.label == "missing").sum()), "decision": D09},
    ])
    proposals["priority"] = proposals.target_fn.rank(ascending=False, method="first").astype(int)
    ctx.table(proposals, "improvement_proposals")
    first_id = proposals.sort_values("priority").id.iloc[0]
    md(f"**B08: {D08}** (đạt {met08}/3 tiêu chí, phạm vi {int(proposals.target_fn[0])} FN ở bài dài). **B09: {D09}** (đạt {met09}/4 tiêu chí, "
       f"phạm vi {int(proposals.target_fn[1])} FN missing). Thứ tự ưu tiên theo số FN trong phạm vi: **{first_id} trước**. Hai giả thuyết chồng lấn nhau "
       "ở nhóm sự kiện phụ trong bài dài, nên nên chạy lần lượt, không gộp; mỗi thực nghiệm là một biến thể duy nhất, so sánh paired với B06. "
       "Đây chỉ là đề xuất. Notebook này không chạy B08 hay B09, và mọi thực nghiệm mới đều cần owner duyệt.")
    """),
    code("""
    ctx.run.write_json("metrics/hypothesis_summary.json", {
        "overlap": OS, "unique_shared": US.to_dict(orient="records"), "b06_recoverable": REC.to_dict(orient="records"),
        "b08_criteria": b08.to_dict(orient="records"), "b08_decision": D08,
        "b09_criteria": b09.to_dict(orient="records"), "b09_decision": D09, "b08_stratified": ST.to_dict(orient="records"), "b09_precision_risk": RISK.to_dict(orient="records"),
        "proposals": proposals.to_dict(orient="records"),
        "note": "oracle / union numbers are reference-based diagnostics, not system performance; decisions are proposals for the owner"})
    md("Đã ghi `metrics/hypothesis_summary.json`.")
    """),
    md("""
    ## E. Kết quả kiểm chứng (post-hoc, sau khi owner duyệt)

    Owner duyệt chạy cả hai đề xuất ngày 2026-12-28, mỗi thực nghiệm một cấu hình, độc lập nhau. B08 chạy với chunk
    **1.024/200** do owner chỉ định (đề xuất ở mục D ghi 2.048/128). Phân tích đầy đủ ở notebook 06; ô dưới đây chỉ đọc
    kết quả chính thức của hai run.
    """),
    code("""
    from se363_experiment_b.analysis.systems import load_systems
    X = load_systems(ctx.root, ("B08", "B09"))
    rows = []
    for e in ("B08", "B09"):
        r = stats.paired_bootstrap(X[e].article_rows, S["B06"].article_rows, ev.bootstrap_resamples, ev.bootstrap_seed)
        t = X[e].metrics["typed_event_micro"]
        rows.append({"id": e, "decision_in_D": {"B08": D08, "B09": D09}[e], "typed_f1": t["f1"], "precision": t["precision"], "recall": t["recall"],
                     "delta_vs_b06": r["difference"], "ci95": r["ci95"], "run": X[e].run_id})
    OUT = pd.DataFrame(rows); ctx.table(OUT, "hypothesis_outcomes")
    md("Kết quả: " + "; ".join(f"**{r.id}** F1 {r.typed_f1:.3f} (ΔF1 so với B06 {r.delta_vs_b06:+.3f}, CI95 {r.ci95})" for r in OUT.itertuples())
       + ". Các tiêu chí ở mục B và C đều đạt, nhưng cả hai can thiệp không cải thiện B06: tiêu chí chỉ cho thấy dư địa, không đảm bảo "
       "phương pháp cụ thể khai thác được dư địa đó.")
    """),
]

# ------------------------------------------------------------------------------------------------ 06
SETUP06 = """
import json
import numpy as np
import pandas as pd
from se363_experiment_b.analysis import events, figures as F, posthoc as PH, stats
from se363_experiment_b.analysis.nb import md, start
from se363_experiment_b.analysis.systems import rescore_check
pd.set_option("display.max_columns", 40); pd.set_option("display.width", 200)
NB = "06_posthoc_b08_b09"
ctx = start(NB, ids=("B06", "B08", "B09"))
S, R, P, ev = ctx.systems, ctx.refs, ctx.preds, ctx.ev
"""

nb06 = [
    md("""
    # 06 — B08 và B09 so với B06 (Dev, post-hoc)

    **B08 và B09 là thực nghiệm khám phá post-hoc.** Cả hai được đề xuất sau khi đã phân tích kết quả Dev (notebook 05)
    và được owner duyệt ngày 2026-12-28. Mỗi thực nghiệm chạy đúng **một cấu hình**, không tìm hyperparameter, không
    thêm seed, độc lập với nhau. Cả hai dùng lại adapter B06 refit chính thức và giữ nguyên evaluator eval-v3.

    - **B09 (multi-pass missing-event recovery):**
      - Pass 1 là prediction Dev của B06 refit, đọc lại và kiểm tra digest, không sinh lại.
      - Pass 2 dùng cùng adapter, prompt B0, chunk plan B0 và decoding B06. Danh sách sự kiện pass 1 được nối sau bài
        báo, kèm yêu cầu chỉ báo sự kiện còn thiếu.
      - Merge giữ nguyên mọi sự kiện pass 1. Một sự kiện pass 2 chỉ được thêm khi mọi evidence nằm nguyên văn trong bài
        (`exact` hoặc `normalized`) và không trùng với sự kiện đã giữ (overlap evidence < 0,5, mọi loại).
      - Không dùng reference ở bất kỳ bước nào trước khi chấm.
    - **B08 (chunk-based):**
      - Adapter, prompt, decoding và output budget của B06 giữ nguyên.
      - Chỉ chunk plan đổi: planner của repo (`plan_article`) với 1.024 token văn bản mỗi chunk, overlap 200 (B06 dùng
        3.000/200).
      - Output từng chunk đi qua post-processing B0 không đổi: gộp sự kiện giữa các chunk khi cùng loại, cùng
        participant và evidence chồng lấn. Mọi lần gộp đều được log.

    Reference do owner gán và duyệt (một annotator). CI là bootstrap theo leakage group (2.000 lần, seed 318) và chỉ phản ánh bất định
    do mẫu Dev.
    """),
    code(SETUP06),
    md("## 0. Kiểm tra nguồn gốc số liệu"),
    code("""
    rescore = pd.DataFrame(rescore_check(S, ctx.ds, ev)); counts = events.check_counts(S, R, P)
    display(rescore)
    assert rescore.identical.all() and counts.identical.all(), "official metrics are not reproduced"
    ctx.table(rescore, "posthoc_provenance_rescore", show=False); ctx.table(counts, "posthoc_provenance_counts", show=False)
    """),
    md("## 1. Metric chính và phụ"),
    code("""
    H = PH.headline_table(S); ctx.table(H.round(4), "posthoc_headline_metrics")
    G = H.rename(columns={"typed_precision": "typed_p", "typed_recall": "typed_r", "typed_f1_ci_lo": "typed_f1_ci_low", "typed_f1_ci_hi": "typed_f1_ci_high"})
    p = F.grouped_prf(G, ctx.fig_dir, "fig19_posthoc_typed_prf", "B06 / B08 / B09: typed P / R / F1 trên Dev (F1 kèm CI95)")
    h = H.set_index("experiment_id")
    ctx.figure(p, "fig19_posthoc_typed_prf", "Typed P/R/F1 của B06, B08, B09; F1 kèm CI95",
               "So sánh trực tiếp hai thực nghiệm post-hoc với B06",
               f"B08 F1 {h.typed_f1['B08']:.3f} (P {h.typed_precision['B08']:.3f}, R {h.typed_recall['B08']:.3f}); "
               f"B09 F1 {h.typed_f1['B09']:.3f}; B06 F1 {h.typed_f1['B06']:.3f}.", NB)
    """),
    md("## 2. Paired bootstrap so với B06 (theo leakage group)"),
    code("""
    rows = []
    for o in ("B08", "B09"):
        for metric, keys in (("typed F1", ("typed_tp", "typed_fp", "typed_fn")), ("detection F1", ("detection_tp", "detection_fp", "detection_fn"))):
            r = stats.paired_bootstrap(S[o].article_rows, S["B06"].article_rows, ev.bootstrap_resamples, ev.bootstrap_seed, keys=keys)
            rows.append({"comparison": f"{o} − B06", "metric": metric, "difference": r["difference"], "ci_lo": r["ci95"][0], "ci_hi": r["ci95"][1],
                         "share_le_0": r["share_le_0"], "units": r["units"],
                         "verdict": "khác B06 (CI không chứa 0)" if r["ci95"][0] > 0 or r["ci95"][1] < 0 else ("trùng hệt B06" if r["ci95"] == [0, 0] else "chưa tách khỏi 0")})
    PB = pd.DataFrame(rows); ctx.table(PB, "posthoc_paired_bootstrap")
    T = PB[PB.metric == "typed F1"].assign(experiment_id=lambda d: [c + (" (trùng hệt B06)" if v == "trùng hệt B06" else "") for c, v in zip(d.comparison, d.verdict)], family="posthoc")
    p = F.family_bars(T, "difference", ctx.fig_dir, "fig20_posthoc_delta_vs_b06", "Chênh lệch typed F1 so với B06 (paired bootstrap, CI95, leakage group)",
                      "ΔF1 so với B06", lo="ci_lo", hi="ci_hi", zero_line=True, fmt="{:+.3f}")
    ctx.figure(p, "fig20_posthoc_delta_vs_b06", "ΔF1 của B08 và B09 so với B06 kèm CI95 paired",
               "Kiểm tra mức cải thiện có tách khỏi bất định của mẫu Dev không",
               "; ".join(f"{r.comparison}: {r.difference:+.3f} [{r.ci_lo:+.3f}; {r.ci_hi:+.3f}], {r.verdict}" for r in T.itertuples()), NB)
    """),
    md("## 3. FN được phục hồi, TP bị mất, FP mới"),
    code("""
    TR = pd.concat([PH.transitions(R, "B06", o) for o in ("B08", "B09")], ignore_index=True)
    TS = PH.transition_summary(TR); ctx.table(TS, "posthoc_transitions")
    NOV = pd.concat([PH.prediction_novelty(S["B06"], S[o], P, ctx.ds, ev.evidence_overlap_threshold) for o in ("B08", "B09")], ignore_index=True)
    NS = PH.novelty_summary(NOV); ctx.table(NS, "posthoc_new_predictions")
    fp_labels = NOV[NOV.is_fp].groupby(["experiment_id", "in_base", "label"]).size().unstack(fill_value=0).reset_index()
    ctx.table(fp_labels, "posthoc_fp_labels")
    st = TS.assign(experiment_id=TS.comparison.str.split(" ").str[0]).merge(NS[["experiment_id", "new_fp"]], on="experiment_id")
    st["experiment_id"] = [f"{e}\\n(+{r} / −{l} / FP+{n})" for e, r, l, n in zip(st.experiment_id, st.recovered, st.lost_tp, st.new_fp)]
    st = st.rename(columns={"recovered": "FN của B06 → TP", "lost_tp": "TP của B06 bị mất", "new_fp": "FP mới (B06 không có)"})
    p = F.stacked(st, ["FN của B06 → TP", "TP của B06 bị mất", "FP mới (B06 không có)"], [F.PAIR["f1"], "#8a8a8a", F.PALETTE[7]], ctx.fig_dir,
                  "fig21_posthoc_transitions", "So với B06: FN phục hồi, TP bị mất, FP mới (Dev)", "số sự kiện", horizontal=True, figsize=(8, 3.4))
    ts = TS.set_index("comparison"); ns = NS.set_index("experiment_id")
    ctx.figure(p, "fig21_posthoc_transitions", "Số FN của B06 được phục hồi, TP bị mất và FP mới của B08/B09",
               "Trả lời trực tiếp: phục hồi bao nhiêu, mất bao nhiêu, thêm bao nhiêu FP",
               f"B08: phục hồi {int(ts.recovered['B08 vs B06'])}/96 FN, mất {int(ts.lost_tp['B08 vs B06'])} TP, {int(ns.new_fp['B08'])} FP mới; "
               f"B09: phục hồi {int(ts.recovered['B09 vs B06'])}, mất {int(ts.lost_tp['B09 vs B06'])}, {int(ns.new_fp['B09'])} FP mới.", NB, width=640)
    """),
    md("## 4. Recall theo số sự kiện, độ dài, vị trí evidence và vai trò sự kiện"),
    code("""
    RG = PH.recall_groups(R, ("B06", "B08", "B09")); ctx.table(RG, "posthoc_recall_groups")
    order = {"event_count_bin": ["[1,2)", "[2,3)", ">=3"], "length_bin": ["<3021", "[3021,4736)", ">=4736"],
             "position": ["title", "start", "middle", "end"], "event_role": ["first event", "second or later"]}
    cols = [(k, g) for k, gs in order.items() for g in gs if ((RG.grouping == k) & (RG.group == g)).any()]
    LBL = {"event_count_bin": "số sự kiện", "length_bin": "độ dài", "position": "vị trí", "event_role": "vai trò"}
    mat = pd.DataFrame({f"{LBL[k]}: {g}": RG[(RG.grouping == k) & (RG.group == g)].set_index("experiment_id").recall for k, g in cols}).loc[["B06", "B08", "B09"]]
    sup = {f"{LBL[k]}: {g}": int(RG[(RG.grouping == k) & (RG.group == g)].support.iloc[0]) for k, g in cols}
    mat.columns = [f"{c}\\n(n={sup[c]})" for c in mat.columns]
    p = F.heatmap(mat, ctx.fig_dir, "fig22_posthoc_recall_groups", "Typed recall theo nhóm sự kiện (Dev; n = sự kiện tham chiếu)",
                  "nhóm", "hệ thống", figsize=(12, 3.2), data=RG)
    LS = PH.long_secondary(R, ("B06", "B08", "B09"), ">=4736"); ctx.table(LS, "posthoc_long_article_secondary_events")
    ls = LS.set_index("experiment_id")
    ctx.figure(p, "fig22_posthoc_recall_groups", "Recall của B06/B08/B09 theo số sự kiện, độ dài, vị trí evidence, vai trò sự kiện",
               "Kiểm tra B08 có giúp bài dài/đa sự kiện/sự kiện giữa-cuối bài không",
               f"Sự kiện thứ 2+ trong bài dài: B06 {int(ls.tp['B06'])}/{int(ls.support['B06'])}, B08 {int(ls.tp['B08'])}/{int(ls.support['B08'])}, "
               f"B09 {int(ls.tp['B09'])}/{int(ls.support['B09'])}.", NB, width=900)
    BG = pd.concat([events.by_group(S, k).assign(grouping=k).rename(columns={k: "group"}) for k in ("length_bin", "event_count_bin")])
    ctx.table(BG, "posthoc_by_article_group")
    """),
    md("## 5. Chẩn đoán B09: pass 2 sinh ra gì"),
    code("""
    s9 = S["B09"].summary
    raw = [json.loads(x) for x in (S["B09"].run_dir / "predictions/dev_raw_outputs.jsonl").read_text().splitlines() if x.strip()]
    n_empty = sum(r["raw_text"].strip() == '{"events": []}' for r in raw)
    cb = pd.read_json(S["B09"].run_dir / "metrics/context_budget.jsonl", lines=True)
    D9 = pd.DataFrame([
        {"item": "request pass 2", "value": s9["chunks"]["requests"]},
        {"item": "request vượt context (bị bỏ qua, không cắt)", "value": s9["chunks"]["skipped_context_budget"]},
        {"item": "prompt dài nhất / giới hạn (token)", "value": f"{s9['chunks']['max_prompt_tokens']} / {s9['chunks']['limit_prompt_tokens']}"},
        {"item": "finish_reason stop / length / error", "value": "/".join(str(s9["finish_reasons"][k]) for k in ("stop", "length", "error"))},
        {"item": "output đúng bằng {\\"events\\": []}", "value": n_empty},
        {"item": "completion token (tổng / trung bình mỗi request)", "value": f"{s9['tokens']['completion']} / {s9['tokens']['completion'] / s9['chunks']['requests']:.1f}"},
        {"item": "candidate pass 2", "value": s9["recovery"]["pass2_candidates"]},
        {"item": "sự kiện được thêm", "value": s9["recovery"]["added"]},
        {"item": "sự kiện pass 1 (giữ nguyên)", "value": s9["recovery"]["pass1_events"]},
    ]).astype({"value": str}); ctx.table(D9, "posthoc_b09_diagnostics")
    same = all(S["B09"].predictions[a]["events"] == S["B06"].predictions[a]["events"] for a in S["B06"].predictions)
    md(f"Prediction cuối của B09 {'**trùng hệt**' if same else 'khác'} B06 trên cả 115 bài. {n_empty}/{len(raw)} output pass 2 là danh sách rỗng, "
       "nên bộ lọc grounding/duplicate không có gì để xét. Context budget: prompt dài nhất "
       f"{int(cb.prompt_tokens.max())} token, giới hạn {int(cb.limit_prompt_tokens.max())}; không request nào bị bỏ qua hay bị cắt.")
    """),
    md("## 6. Chẩn đoán B08: chunk, merge và nguồn FP"),
    code("""
    s8 = S["B08"].summary
    D8 = pd.DataFrame([{"item": k, "value": str(v)} for k, v in {
        "request (chunk)": s8["chunks"]["requests"], "B06 request": 117,
        "chunk mỗi bài (trung bình / tối đa)": f"{s8['chunks']['chunks_per_article']['mean']} / {s8['chunks']['chunks_per_article']['max']}",
        "bài nhiều chunk": s8["chunks"]["chunks_per_article"]["multi_chunk_articles"],
        "request vượt context": s8["chunks"]["skipped_context_budget"],
        "finish_reason stop / length / error": "/".join(str(s8["finish_reasons"][k]) for k in ("stop", "length", "error")),
        **{f"merge: {k}": v for k, v in s8["merge"].items()}}.items()]); ctx.table(D8, "posthoc_b08_diagnostics")
    a8 = pd.DataFrame(S["B08"].article_rows).drop(columns=["n_chunks"], errors="ignore").merge(pd.DataFrame(
        [{"article_id": a, "n_chunks": p["n_chunks"]} for a, p in S["B08"].predictions.items()]), on="article_id")
    a6 = pd.DataFrame(S["B06"].article_rows)[["article_id", "typed_tp", "typed_fp", "typed_fn", "predicted_events"]]
    CH = a8.merge(a6, on="article_id", suffixes=("", "_b06")).groupby("n_chunks").agg(
        articles=("article_id", "size"), reference_events=("reference_events", "sum"),
        b06_pred=("predicted_events_b06", "sum"), b08_pred=("predicted_events", "sum"),
        b06_tp=("typed_tp_b06", "sum"), b08_tp=("typed_tp", "sum"), b06_fp=("typed_fp_b06", "sum"), b08_fp=("typed_fp", "sum")).reset_index()
    ctx.table(CH, "posthoc_b08_by_n_chunks")
    pl = P[P.experiment_id.isin(["B06", "B08"]) & ~P.typed_match].groupby(["experiment_id", "label"]).size().unstack(fill_value=0)
    ctx.table(pl.reset_index(), "posthoc_fp_label_b06_b08")
    md("Theo số chunk của bài: " + "; ".join(f"{int(r.n_chunks)} chunk ({int(r.articles)} bài): dự đoán {int(r.b06_pred)}→{int(r.b08_pred)}, "
       f"TP {int(r.b06_tp)}→{int(r.b08_tp)}, FP {int(r.b06_fp)}→{int(r.b08_fp)}" for r in CH.itertuples()) + ".")
    """),
    md("## 7. Latency và chi phí thực tế"),
    code("""
    b06_sec = S["B06"].summary["generation"]["refit"]["splits"]["dev"]["timing"]["pass1"]["seconds"]
    EF = PH.efficiency(S, b06_sec); ctx.table(EF, "posthoc_efficiency")
    cost = PH.cost_record(ctx.root); inv = cost["vast_invoice_lines_usd"]
    CO = pd.DataFrame([{"line": k, **v} for k, v in inv.items() if isinstance(v, dict)] + [{"line": "total", "amount": inv["total"]}])
    ctx.table(CO, "posthoc_gpu_cost")
    ef = EF.set_index("experiment_id")
    md(f"Một RTX 4090 ({cost['instance']['dph_total_usd']} USD/giờ) dùng chung cho cả hai, thuê từ {cost['instance']['created_utc']} đến "
       f"{cost['instance']['destroyed_utc']}. Hoá đơn Vast: **{inv['total']} USD** (ngân sách duyệt {cost['approved_budget_usd']} USD). "
       f"Credit {cost['credit_usd']['before']} → {cost['credit_usd']['after']} USD. Thời gian sinh Dev đo được: B06 {b06_sec:.1f} s, "
       f"B09 {ef.dev_generation_seconds['B09']:.1f} s (chỉ pass 2), B08 {ef.dev_generation_seconds['B08']:.1f} s.")
    """),
    md("## 8. Kết luận về giả thuyết (tính từ số liệu ở trên)"),
    code("""
    pb = PB.set_index(["comparison", "metric"])
    def verdict(o):
        d = pb.loc[(f"{o} − B06", "typed F1")]
        if d.ci_lo > 0: return "ủng hộ (F1 tăng, CI không chứa 0)"
        if d.ci_hi < 0: return "không ủng hộ (F1 giảm, CI không chứa 0)"
        if d.difference == 0 and d.ci_lo == 0 and d.ci_hi == 0: return "không ủng hộ (không thay đổi prediction nào)"
        return "không ủng hộ" + (" (F1 giảm, CI còn chứa 0)" if d.difference < 0 else " (F1 tăng nhẹ nhưng CI còn chứa 0)")
    CON = pd.DataFrame([
        {"experiment": "B09", "question": "Giải quyết lỗi missing event?", "recovered_fn": int(ts.recovered["B09 vs B06"]), "lost_tp": int(ts.lost_tp["B09 vs B06"]),
         "new_fp": int(ns.new_fp["B09"]), "delta_typed_f1": pb.loc[("B09 − B06", "typed F1")].difference, "verdict": verdict("B09")},
        {"experiment": "B08", "question": "Cải thiện sự kiện phụ trong bài dài?", "recovered_fn": int(ts.recovered["B08 vs B06"]), "lost_tp": int(ts.lost_tp["B08 vs B06"]),
         "new_fp": int(ns.new_fp["B08"]), "delta_typed_f1": pb.loc[("B08 − B06", "typed F1")].difference, "verdict": verdict("B08")}])
    ctx.table(CON, "posthoc_conclusions")
    improved = [r.experiment for r in CON.itertuples() if r.verdict.startswith("ủng hộ")]
    md("**Pipeline đề xuất cho Final Test: B06 refit** (một pass, chunk 3.000/200). "
       + ("Không thực nghiệm post-hoc nào cải thiện được B06 một cách chắc chắn, nên B08/B09 không vào Test. " if not improved else
          f"{', '.join(improved)} cải thiện trên Dev nhưng là post-hoc, nên chỉ được ghi nhận, không thay thế lựa chọn đã chốt trước. ")
       + "Quyết định cuối thuộc về owner.")
    ctx.run.write_json("metrics/posthoc_comparison.json", {
        "headline": H.to_dict(orient="records"), "paired_bootstrap": PB.to_dict(orient="records"),
        "transitions": TS.to_dict(orient="records"), "new_predictions": NS.to_dict(orient="records"),
        "long_article_secondary": LS.to_dict(orient="records"), "b09_diagnostics": D9.to_dict(orient="records"),
        "b08_diagnostics": D8.to_dict(orient="records"), "b08_by_n_chunks": CH.to_dict(orient="records"), "efficiency": EF.to_dict(orient="records"),
        "gpu_cost": cost, "conclusions": CON.to_dict(orient="records"), "recommended_for_final_test": "B06 refit",
        "note": "B08/B09 are post-hoc exploratory experiments (one configuration each) proposed after the Dev analysis"})
    md("Đã ghi `metrics/posthoc_comparison.json`.")
    """),
]

# ------------------------------------------------------------------------------------------------ 07
SETUP07 = """
import json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from se363_experiment_a.figures import save as save_fig
from se363_experiment_b.analysis import events, figures as F, posthoc as PH, stats, extension as XA
from se363_experiment_b.analysis.nb import md, start
from se363_experiment_b.analysis.systems import rescore_check
pd.set_option("display.max_columns", 40); pd.set_option("display.width", 200)
NB = "07_extension_bx01_bx02"
ctx = start(NB, ids=("B06", "B06I", "BX01", "BX02"))
S, R, P, ev = ctx.systems, ctx.refs, ctx.preds, ctx.ev
IDS4 = ["B06", "B06I", "BX01", "BX02"]
"""

nb07 = [
    md("""
    # 07 — Experiment B Extension: BX01 và BX02 so với B06 (Dev, exploratory)

    **Thực nghiệm mở rộng, khám phá (exploratory).** Owner duyệt ngày 2026-12-28, **sau** Final Test. Chỉ dùng Train và
    Dev; mỗi thực nghiệm một cấu hình, một seed, không tìm hyperparameter. Lựa chọn mô hình chính thức (B06 refit),
    frozen manifest và kết quả Test không thay đổi. Evaluator eval-v3 và taxonomy giữ nguyên.

    - **BX01, hybrid event verification** (lấy cảm hứng từ Reflective Agreement, EMNLP 2025; điều chỉnh, không tái lập):
      - giữ nguyên mọi sự kiện của B06 refit;
      - mỗi sự kiện B03 là một ứng viên, lọc bằng luật cố định (taxonomy, evidence nguyên văn `exact`/`normalized`,
        không trùng B06 hay ứng viên trước theo overlap evidence ≥ 0,5);
      - Qwen3-4B gốc làm verifier (guideline trong system prompt, toàn bài, danh sách sự kiện B06, một ứng viên) trả
        ACCEPT/REJECT; chỉ ứng viên ACCEPT được thêm;
      - không dùng nhãn Dev ở bất kỳ bước nào trước khi chấm.
    - **BX02, event-type-conditioned QLoRA** (lấy cảm hứng từ instruction tuning theo guideline, Findings ACL 2025):
      - một request cho mỗi (chunk, loại sự kiện), kèm định nghĩa loại đó từ guideline;
      - một model duy nhất, tiếp tục train QLoRA từ adapter **B06 inner** (chỉ học inner-train), early stopping trên
        inner-val; mọi cặp dương + cặp âm lấy mẫu tất định 10 %;
      - suy luận đủ 6 loại cho mọi bài Dev, merge theo luật đăng ký trước.
      - Không refit, nên ngoài so sánh với B06 refit (chính thức), BX02 được so với **B06I** (adapter B06 inner trên Dev,
        cùng dữ liệu train), đây là so sánh có kiểm soát.

    Reference do owner gán và duyệt (một annotator, chưa đo agreement). CI là bootstrap theo leakage group (2.000 lần,
    seed 318), chỉ phản ánh bất định của mẫu Dev, không phản ánh bất định do seed. Các con số "naive union",
    "oracle" và "would be TP" đọc nhãn Dev: chỉ để chẩn đoán, không phải hiệu năng của hệ thống.
    """),
    code(SETUP07),
    md("## 0. Kiểm tra nguồn gốc số liệu"),
    code("""
    rescore = pd.DataFrame(rescore_check({k: S[k] for k in ("B06", "BX01", "BX02")}, ctx.ds, ev)); counts = events.check_counts(S, R, P)
    display(rescore); display(counts)
    assert rescore.identical.all() and counts.identical.all(), "official metrics are not reproduced"
    ctx.table(rescore, "extension_provenance_rescore", show=False); ctx.table(counts, "extension_provenance_counts", show=False)
    """),
    md("## 1. Metric chính và phụ"),
    code("""
    H = PH.headline_table(S); ctx.table(H.round(4), "extension_headline_metrics")
    extra = pd.DataFrame([{"experiment_id": k, "typed_macro_f1": S[k].metrics.get("typed_event_macro_f1"),
                           "evidence_f1_on_matches": S[k].metrics.get("evidence_tokens_on_detection_matches", {}).get("f1"),
                           "article_failure_rate": S[k].metrics.get("article_failure_rate")} for k in IDS4])
    ctx.table(extra, "extension_secondary_metrics")
    G = H.rename(columns={"typed_precision": "typed_p", "typed_recall": "typed_r", "typed_f1_ci_lo": "typed_f1_ci_low", "typed_f1_ci_hi": "typed_f1_ci_high"})
    p = F.grouped_prf(G, ctx.fig_dir, "fig23_extension_typed_prf", "B06 / B06I / BX01 / BX02: typed P / R / F1 trên Dev (F1 kèm CI95)")
    h = H.set_index("experiment_id")
    ctx.figure(p, "fig23_extension_typed_prf", "Typed P/R/F1 của B06 refit, B06 inner, BX01, BX02; F1 kèm CI95",
               "So sánh trực tiếp hai thực nghiệm mở rộng với B06",
               "; ".join(f"{k} F1 {h.typed_f1[k]:.3f} (P {h.typed_precision[k]:.3f}, R {h.typed_recall[k]:.3f})" for k in IDS4) + ".", NB)
    """),
    md("## 2. Paired bootstrap (theo leakage group, 2.000 lần, seed 318)"),
    code("""
    rows = []
    pairs = [("BX01", "B06"), ("BX02", "B06"), ("BX02", "B06I"), ("BX02", "BX01")]
    for o, b in pairs:
        for metric, keys in (("typed F1", ("typed_tp", "typed_fp", "typed_fn")), ("detection F1", ("detection_tp", "detection_fp", "detection_fn"))):
            r = stats.paired_bootstrap(S[o].article_rows, S[b].article_rows, ev.bootstrap_resamples, ev.bootstrap_seed, keys=keys)
            rows.append({"comparison": f"{o} − {b}", "metric": metric, "difference": r["difference"], "ci_lo": r["ci95"][0], "ci_hi": r["ci95"][1],
                         "share_le_0": r["share_le_0"], "units": r["units"],
                         "verdict": "khác (CI không chứa 0)" if r["ci95"][0] > 0 or r["ci95"][1] < 0 else "chưa tách khỏi 0"})
    PB = pd.DataFrame(rows); ctx.table(PB, "extension_paired_bootstrap")
    T = PB[PB.metric == "typed F1"].assign(experiment_id=lambda d: d.comparison, family="extension")
    p = F.family_bars(T, "difference", ctx.fig_dir, "fig24_extension_delta", "Chênh lệch typed F1 (paired bootstrap, CI95, leakage group)",
                      "ΔF1", lo="ci_lo", hi="ci_hi", zero_line=True, fmt="{:+.3f}")
    ctx.figure(p, "fig24_extension_delta", "ΔF1 của BX01/BX02 so với B06 refit, B06 inner và giữa hai thực nghiệm",
               "Kiểm tra mức thay đổi có tách khỏi bất định của mẫu Dev không",
               "; ".join(f"{r.comparison}: {r.difference:+.3f} [{r.ci_lo:+.3f}; {r.ci_hi:+.3f}], {r.verdict}" for r in T.itertuples()), NB)
    """),
    md("## 3. FN được phục hồi, TP bị mất, FP mới (so với B06 refit; BX02 thêm so với B06I)"),
    code("""
    TR = pd.concat([PH.transitions(R, b, o) for o, b in (("BX01", "B06"), ("BX02", "B06"), ("BX02", "B06I"))], ignore_index=True)
    TS = PH.transition_summary(TR); ctx.table(TS, "extension_transitions")
    NOV = pd.concat([PH.prediction_novelty(S["B06"], S[o], P, ctx.ds, ev.evidence_overlap_threshold) for o in ("BX01", "BX02")], ignore_index=True)
    NS = PH.novelty_summary(NOV); ctx.table(NS, "extension_new_predictions")
    fp_labels = NOV[NOV.is_fp].groupby(["experiment_id", "in_base", "label"]).size().unstack(fill_value=0).reset_index()
    ctx.table(fp_labels, "extension_fp_labels")
    st = TS[TS.comparison.str.endswith("vs B06")].assign(experiment_id=lambda d: d.comparison.str.split(" ").str[0]).merge(NS[["experiment_id", "new_fp"]], on="experiment_id")
    st["experiment_id"] = [f"{e}\\n(+{r} / −{l} / FP+{n})" for e, r, l, n in zip(st.experiment_id, st.recovered, st.lost_tp, st.new_fp)]
    st = st.rename(columns={"recovered": "FN của B06 → TP", "lost_tp": "TP của B06 bị mất", "new_fp": "FP mới (B06 không có)"})
    p = F.stacked(st, ["FN của B06 → TP", "TP của B06 bị mất", "FP mới (B06 không có)"], [F.PAIR["f1"], "#8a8a8a", F.PALETTE[7]], ctx.fig_dir,
                  "fig25_extension_transitions", "So với B06 refit: FN phục hồi, TP bị mất, FP mới (Dev)", "số sự kiện", horizontal=True, figsize=(8, 3.4))
    ts = TS.set_index("comparison"); ns = NS.set_index("experiment_id")
    ctx.figure(p, "fig25_extension_transitions", "Số FN của B06 được phục hồi, TP bị mất và FP mới của BX01/BX02",
               "Trả lời trực tiếp: phục hồi bao nhiêu, mất bao nhiêu, thêm bao nhiêu FP",
               "; ".join(f"{e}: phục hồi {int(ts.recovered[f'{e} vs B06'])}/{int(ts.base_fn[f'{e} vs B06'])} FN, mất {int(ts.lost_tp[f'{e} vs B06'])} TP, "
                         f"{int(ns.new_fp[e])} FP mới" for e in ("BX01", "BX02")) + ".", NB, width=640)
    """),
    md("""
    ## 4. BX01: verifier quyết định gì

    Nhãn "would be TP" cho biết ứng viên có thành TP không nếu được thêm vào B06 (cùng các ứng viên đã lọc khác của
    bài, theo matching một-một của evaluator). Nhãn này đọc reference, chỉ để đánh giá verifier sau khi chạy.
    """),
    code("""
    C = XA.bx01_candidates(ctx.root, S["BX01"], S["B06"], ctx.ds, ev)
    ctx.table(C.drop(columns=["verifier_reason"]), "bx01_candidate_decisions", show=False)
    VQ = XA.verifier_quality(C); ctx.table(VQ, "bx01_verifier_quality")
    VT = XA.verifier_by_type(C); ctx.table(VT, "bx01_verifier_by_type")
    UO, AUD = XA.union_oracle(ctx.root, ctx.ds, ev)
    bx = H.set_index("experiment_id").loc["BX01"]
    UO = pd.concat([UO, pd.DataFrame([{"system": "BX01 (verifier)", "typed_precision": bx.typed_precision, "typed_recall": bx.typed_recall,
                                       "typed_f1": bx.typed_f1, "typed_f1_ci_lo": bx.typed_f1_ci_lo, "typed_f1_ci_hi": bx.typed_f1_ci_hi,
                                       "tp": bx.tp, "fp": bx.fp, "fn": bx.fn, "zero_event_fp_rate": bx.zero_event_fp_rate}])], ignore_index=True)
    ctx.table(UO, "bx01_union_oracle_comparison")
    order = ["B06_refit", "BX01 (verifier)", "naive_union", "oracle_upper_bound"]
    U = UO.set_index("system").loc[order].reset_index()
    F.setup(); fig, ax = plt.subplots(figsize=(7.2, 3.4))
    xs = np.arange(len(U)); w = 0.26
    for k, (col, lab, colr) in enumerate((("typed_precision", "precision", F.PALETTE[0]), ("typed_recall", "recall", F.PALETTE[1]), ("typed_f1", "F1", F.PAIR["f1"]))):
        b = ax.bar(xs + (k - 1) * w, U[col], w * 0.92, color=colr, label=lab)
        ax.bar_label(b, fmt="%.3f", fontsize=7, padding=2)
    ax.set_xticks(xs, ["B06 refit", "BX01\\n(verifier)", "naive union\\n(chẩn đoán)", "oracle\\n(chẩn đoán)"])
    ax.set_ylim(0, 0.85); ax.set_ylabel("typed micro"); ax.legend(fontsize=8, ncol=3, loc="upper left", frameon=False)
    ax.set_title("BX01 nằm giữa B06, naive union và oracle (Dev)")
    p = save_fig(fig, ctx.fig_dir, "fig26_bx01_union_oracle", U)
    vq = VQ.set_index("item").value
    ctx.figure(p, "fig26_bx01_union_oracle", "Typed P/R/F1 của B06, BX01, naive union (mọi ứng viên đã lọc) và oracle (chỉ ứng viên đúng)",
               "Đặt BX01 giữa cận dưới (không thêm gì), thêm tất cả và cận trên",
               f"Verifier thấy {vq['candidates seen by the verifier']} ứng viên, ACCEPT {vq['ACCEPT']}; precision {vq['verifier precision']}, "
               f"recall {vq['verifier recall']} (tỉ lệ ứng viên đúng {vq['base rate of correct candidates']}).", NB, width=640)
    REJ = C[(C.filter_reason == "to_verifier") & ~C.added & C.would_be_tp.astype(bool)]
    ACC = C[C.added & ~C.would_be_tp.astype(bool)]
    md(f"Ứng viên đúng bị REJECT: {len(REJ)}; ứng viên sai được ACCEPT: {len(ACC)}. Lý do của verifier được giữ trong "
       "`predictions/dev_candidate_log.jsonl` của run (git-ignored, có trích dẫn bài báo).")
    pf = P[(P.experiment_id == "BX01")].merge(NOV[NOV.experiment_id == "BX01"][["article_id", "pred_index", "in_base"]], on=["article_id", "pred_index"])
    ctx.table(pf[~pf.in_base & ~pf.typed_match].groupby("label").size().rename("added_fp").reset_index(), "bx01_added_fp_labels")
    """),
    md("## 5. BX02: theo loại sự kiện"),
    code("""
    PT = events.per_type(S); ctx.table(PT, "extension_per_type")
    piv = PT.pivot_table(index="event_type", columns="experiment_id", values="f1").reindex(columns=IDS4)
    p = F.heatmap(piv, ctx.fig_dir, "fig27_extension_per_type_f1", "Typed F1 theo loại sự kiện (Dev)", "hệ thống", "loại sự kiện", figsize=(7, 3.6), data=PT)
    ctx.figure(p, "fig27_extension_per_type_f1", "F1 theo loại sự kiện của B06, B06I, BX01, BX02",
               "Kiểm tra BX02 có giúp loại nào (giả thuyết: loại hiếm và loại dễ nhầm)",
               "; ".join(f"{t}: B06 {piv.loc[t, 'B06']:.2f}, B06I {piv.loc[t, 'B06I']:.2f}, BX02 {piv.loc[t, 'BX02']:.2f}" for t in piv.index) + ".", NB)
    NEG = XA.negative_prompt_fp(S["BX02"], ctx.ds); ctx.table(NEG, "bx02_negative_prompts")
    MLOG, MBT = XA.merge_summary(S["BX02"]); ctx.table(MBT, "bx02_merge_by_type")
    mm = MLOG[MLOG.type_mismatch] if len(MLOG) else MLOG
    ctx.table(mm.groupby(["prompt_type", "event_type"]).size().rename("events").reset_index() if len(mm) else pd.DataFrame(), "bx02_type_mismatch")
    md(f"Prompt âm (bài không có sự kiện loại đó): {int(NEG.negative_prompts.sum())}, có output ở {int(NEG.negative_with_output.sum())} "
       f"({NEG.negative_with_output.sum() / NEG.negative_prompts.sum():.1%}), sinh {int(NEG.events_on_negative_prompts.sum())} sự kiện. "
       f"Sau merge: {int(MBT.duplicate_dropped.sum()) if len(MBT) else 0} sự kiện trùng cùng loại bị bỏ, "
       f"{int(MBT.type_mismatch.sum()) if len(MBT) else 0} sự kiện khác loại với prompt (giữ nguyên loại model ghi, có log), "
       f"{int(MBT.cross_type_near_duplicates_kept.sum()) if len(MBT) else 0} cặp gần trùng khác loại được giữ.")
    """),
    md("## 6. Recall theo số sự kiện, độ dài, vị trí evidence, vai trò, nhiều sự kiện cùng loại"),
    code("""
    RG = PH.recall_groups(R, IDS4); ctx.table(RG, "extension_recall_groups")
    order = {"event_count_bin": ["[1,2)", "[2,3)", ">=3"], "length_bin": ["<3021", "[3021,4736)", ">=4736"],
             "position": ["title", "start", "middle", "end"], "event_role": ["first event", "second or later"]}
    cols = [(k, g) for k, gs in order.items() for g in gs if ((RG.grouping == k) & (RG.group == g)).any()]
    LBL = {"event_count_bin": "số sự kiện", "length_bin": "độ dài", "position": "vị trí", "event_role": "vai trò"}
    mat = pd.DataFrame({f"{LBL[k]}: {g}": RG[(RG.grouping == k) & (RG.group == g)].set_index("experiment_id").recall for k, g in cols}).loc[IDS4]
    sup = {f"{LBL[k]}: {g}": int(RG[(RG.grouping == k) & (RG.group == g)].support.iloc[0]) for k, g in cols}
    mat.columns = [f"{c}\\n(n={sup[c]})" for c in mat.columns]
    p = F.heatmap(mat, ctx.fig_dir, "fig28_extension_recall_groups", "Typed recall theo nhóm sự kiện (Dev; n = sự kiện tham chiếu)",
                  "nhóm", "hệ thống", figsize=(12, 3.6), data=RG)
    ST = XA.same_type_multi(R, IDS4); ctx.table(ST, "extension_same_type_multi")
    stt = ST.set_index(["experiment_id", "group"])
    g2 = ">=2 of its type in the article"
    ctx.figure(p, "fig28_extension_recall_groups", "Recall của B06/B06I/BX01/BX02 theo số sự kiện, độ dài, vị trí evidence, vai trò",
               "Kiểm tra phương pháp nào giúp sự kiện phụ, bài dài, bài nhiều sự kiện",
               "Sự kiện trong bài có ≥ 2 sự kiện cùng loại: " + "; ".join(
                   f"{k} {int(stt.tp[(k, g2)])}/{int(stt.support[(k, g2)])}" for k in IDS4 if (k, g2) in stt.index) + ".", NB, width=900)
    """),
    md("## 7. Phân rã lỗi: detection, classification, evidence matching, participant"),
    code("""
    ED = XA.error_decomposition(R, P, IDS4); ctx.table(ED, "extension_error_decomposition")
    PA = H[["experiment_id", "participants_matched_f1", "participants_e2e_f1", "exact_verbatim_grounding_rate", "ungrounded_evidence_rate",
            "zero_event_fp_rate", "event_count_mae"]]
    ctx.table(PA, "extension_participant_evidence")
    fn = ED[ED.side.str.startswith("reference")].set_index("experiment_id").reindex(IDS4)
    fp = ED[ED.side.str.startswith("prediction")].set_index("experiment_id").reindex(IDS4)
    parts_fn = [c for c in ("missing", "wrong_type", "evidence_mismatch", "other_ambiguous", "invalid_output") if c in fn]
    parts_fp = [c for c in ("spurious", "wrong_type", "evidence_mismatch", "duplicate", "other_ambiguous") if c in fp]
    F.setup(); fig, axes = plt.subplots(1, 2, figsize=(11, 3.9), sharey=True)
    pal = [F.PALETTE[i] for i in (7, 3, 0, 5, 6)]
    for ax, tab, parts, title in ((axes[0], fn, parts_fn, "FN theo nguyên nhân (phía reference)"), (axes[1], fp, parts_fp, "FP theo nguyên nhân (phía prediction)")):
        left = np.zeros(len(tab))
        for c, colr in zip(parts, pal):
            v = tab[c].fillna(0).to_numpy(); ax.barh(IDS4, v, left=left, color=colr, label=c, edgecolor="white", linewidth=2); left += v
        for y, tot in enumerate(left): ax.text(tot + 0.5, y, str(int(tot)), va="center", fontsize=8)
        ax.set_title(title, fontsize=10); ax.legend(fontsize=7, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3); ax.invert_yaxis()
    p = save_fig(fig, ctx.fig_dir, "fig29_extension_error_decomposition", ED)
    ctx.figure(p, "fig29_extension_error_decomposition", "Phân rã FN và FP theo nhãn lỗi chẩn đoán",
               "Tách lỗi detection (missing/spurious), classification (wrong_type), evidence matching",
               "; ".join(f"{k}: missing {int(fn.loc[k].get('missing', 0))}, wrong_type FN {int(fn.loc[k].get('wrong_type', 0))}, "
                         f"spurious {int(fp.loc[k].get('spurious', 0))}" for k in IDS4) + ".", NB, width=900)
    """),
    md("## 8. BX02: training và validation loss"),
    code("""
    hist = pd.read_json(S["BX02"].run_dir / "metrics/training_history.jsonl", lines=True)
    e0 = json.loads((S["BX02"].run_dir / "metrics/initial_val_loss.json").read_text())
    LS = pd.concat([pd.DataFrame([{"epoch": 0, "val_loss": e0["val_loss"]}]), hist[["epoch", "train_loss", "val_loss", "train_seconds", "val_seconds", "peak_gpu_allocated_gib"]]], ignore_index=True)
    ctx.table(LS, "bx02_training_curve")
    b6 = pd.read_json(S["B06"].run_dir / "metrics/training_history.jsonl", lines=True); b6 = b6[b6.phase == "inner"]
    F.setup(); fig, ax = plt.subplots(figsize=(6.5, 3.4))
    ax.plot(LS.epoch, LS.val_loss, marker="o", color=F.PALETTE[1], linewidth=2, label="BX02 inner-val loss (per-type requests)")
    ax.plot(LS.epoch[1:], LS.train_loss[1:], marker="s", color=F.PALETTE[0], linewidth=2, label="BX02 train loss")
    ax.set_xticks(LS.epoch); ax.set_xlabel("epoch BX02 (0 = adapter B06 inner trước khi train tiếp)"); ax.set_ylabel("token cross-entropy")
    ax.set_title("BX02: loss theo epoch"); ax.legend(fontsize=8, frameon=False)
    p = save_fig(fig, ctx.fig_dir, "fig30_bx02_loss", LS)
    s2 = S["BX02"].summary["training_inner"]
    ctx.figure(p, "fig30_bx02_loss", "Train và inner-val loss của BX02 (epoch 0 = adapter B06 inner)",
               "Kiểm tra hội tụ và early stopping", f"best epoch {s2.get('best_epoch')}, inner-val loss {e0['val_loss']:.4f} → {-s2['best_score']:.4f}; "
               f"loss của BX02 tính trên request theo loại nên không so trực tiếp với loss B06 ({b6.val_loss.min():.4f}).", NB, width=600)
    """),
    md("## 9. Latency và chi phí thực tế"),
    code("""
    EF = XA.efficiency(S); ctx.table(EF, "extension_efficiency")
    cost = XA.cost_record(ctx.root)
    if cost:
        inv = cost["vast_invoice_lines_usd"]
        CO = pd.DataFrame([{"line": k, **v} for k, v in inv.items() if isinstance(v, dict)] + [{"line": "total", "amount": inv["total"]}])
        ctx.table(CO, "extension_gpu_cost")
        md(f"Một RTX 4090 ({cost['instance']['dph_total_usd']} USD/giờ) dùng chung cho cả hai, thuê từ {cost['instance']['created_utc']} đến "
           f"{cost['instance']['destroyed_utc']}. Hoá đơn Vast: **{inv['total']} USD** (phân bổ {cost['approved_budget_usd']} USD). "
           f"Credit {cost['credit_usd']['before']} → {cost['credit_usd']['after']} USD.")
    ef = EF.set_index("experiment_id")
    md(f"Sinh Dev: B06 {ef.dev_generation_seconds['B06']:.1f} s (117 request); BX02 {ef.dev_generation_seconds['BX02']:.1f} s "
       f"({int(ef.requests['BX02'])} request, ×{ef.vs_b06_generation['BX02']} so với B06); BX01 thêm {ef.dev_generation_seconds['BX01 (verifier only)']:.1f} s "
       "verifier (cộng thời gian sinh B03 và B06 đã có).")
    """),
    md("## 10. Kết luận về giả thuyết (tính từ số liệu ở trên)"),
    code("""
    pb = PB.set_index(["comparison", "metric"])
    def verdict(c):
        d = pb.loc[(c, "typed F1")]
        if d.ci_lo > 0: return "ủng hộ (F1 tăng, CI không chứa 0)"
        if d.ci_hi < 0: return "không ủng hộ (F1 giảm, CI không chứa 0)"
        return "chưa đủ bằng chứng" + (" (F1 giảm, CI còn chứa 0)" if d.difference < 0 else " (F1 tăng, CI còn chứa 0)")
    CON = pd.DataFrame([
        {"experiment": "BX01", "question": "Verifier thêm ứng viên B03 có tăng recall của B06 mà giữ precision?", "comparison": "BX01 − B06",
         "recovered_fn": int(ts.recovered["BX01 vs B06"]), "lost_tp": int(ts.lost_tp["BX01 vs B06"]), "new_fp": int(ns.new_fp["BX01"]),
         "delta_typed_f1": pb.loc[("BX01 − B06", "typed F1")].difference, "verdict": verdict("BX01 − B06")},
        {"experiment": "BX02", "question": "Prompt theo từng loại có cải thiện B06 (chính thức)?", "comparison": "BX02 − B06",
         "recovered_fn": int(ts.recovered["BX02 vs B06"]), "lost_tp": int(ts.lost_tp["BX02 vs B06"]), "new_fp": int(ns.new_fp["BX02"]),
         "delta_typed_f1": pb.loc[("BX02 − B06", "typed F1")].difference, "verdict": verdict("BX02 − B06")},
        {"experiment": "BX02", "question": "So với adapter cùng dữ liệu train (B06 inner)?", "comparison": "BX02 − B06I",
         "recovered_fn": int(ts.recovered["BX02 vs B06I"]), "lost_tp": int(ts.lost_tp["BX02 vs B06I"]), "new_fp": None,
         "delta_typed_f1": pb.loc[("BX02 − B06I", "typed F1")].difference, "verdict": verdict("BX02 − B06I")}])
    ctx.table(CON, "extension_conclusions")
    md("Kết luận chỉ áp dụng cho **đúng một cấu hình, một seed** của mỗi thực nghiệm trên 115 bài Dev; một kết quả âm tính không cho "
       "thấy cả họ phương pháp thất bại. Lựa chọn mô hình chính thức (B06 refit) và kết quả Test không thay đổi.")
    ctx.run.write_json("metrics/extension_comparison.json", {
        "headline": H.to_dict(orient="records"), "secondary": extra.to_dict(orient="records"), "paired_bootstrap": PB.to_dict(orient="records"),
        "transitions": TS.to_dict(orient="records"), "new_predictions": NS.to_dict(orient="records"),
        "bx01_verifier_quality": VQ.to_dict(orient="records"), "bx01_union_oracle": UO.to_dict(orient="records"),
        "bx02_negative_prompts": NEG.to_dict(orient="records"), "bx02_merge_by_type": MBT.to_dict(orient="records"),
        "same_type_multi": ST.to_dict(orient="records"), "error_decomposition": ED.to_dict(orient="records"),
        "bx02_training_curve": LS.to_dict(orient="records"), "efficiency": EF.to_dict(orient="records"), "gpu_cost": cost,
        "conclusions": CON.to_dict(orient="records"),
        "note": "Experiment B Extension: exploratory, Train/Dev only, one configuration and one seed each; official selection unchanged"})
    md("Đã ghi `metrics/extension_comparison.json`.")
    """),
]

if __name__ == "__main__":
    for name, cells in (
        ("01_model_comparison", nb01),
        ("02_event_error_analysis", nb02),
        ("03_participant_evidence_analysis", nb03),
        ("04_qualitative_error_analysis", nb04),
        ("05_improvement_hypotheses", nb05),
        ("06_posthoc_b08_b09", nb06),
        ("07_extension_bx01_bx02", nb07),
    ):
        write(OUT / f"{name}.ipynb", cells)
        print("wrote", OUT / f"{name}.ipynb")
