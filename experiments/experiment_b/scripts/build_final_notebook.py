"""Write the final comparison notebook of Experiment B (``B10_final_comparison.ipynb``, like Experiment A's A09).

It reads the frozen manifest, the model selection report, the scored Test outputs of B00 / B03 / B06 and the
Dev systems; it writes tables, figures (PNG 300 DPI + SVG + CSV) and ``metrics/final_comparison.json`` into
``experiments/outputs/experiment_b/_final/comparison/``. It never re-scores, re-selects or tunes.

    uv run --locked --extra cpu python scripts/build_final_notebook.py
    HF_HUB_OFFLINE=1 uv run --locked --extra cpu se363-exp-b final-report     # executes it
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nbbuild import code, md, write  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "experiments/notebooks/experiment_b/B10_final_comparison.ipynb"


def cells() -> list:
    return [
        md("""
        # B10 — So sánh cuối và Final Test của Experiment B

        Experiment B, Business Event Extraction. Notebook này **không phải một thực nghiệm**: nó tổng hợp 11 cấu hình
        trên Dev và kết quả Test của đúng ba hệ đã freeze (B00, B03, B06 refit), như notebook A09 của Experiment A.

        - Test được mở **một lần**, sau khi Model Selection Report và Frozen Evaluation Manifest đã được ghi.
        - Prediction Test được sinh trên GPU thuê mà không nạp nhãn; nhãn chỉ được dùng để chấm điểm local
          (`se363-exp-b test-score`, eval-v3 giữ nguyên).
        - Notebook chỉ đọc các file đã chấm; không chấm lại, không chọn lại model, không tuning.
        - Reference là **prelabel do LLM tạo**, chưa được kiểm định độc lập toàn bộ. Mỗi cấu hình chỉ có **một seed**:
          CI phản ánh bất định do mẫu bài, không phản ánh biến động giữa các seed.
        """),
        code("""
        import json
        import pandas as pd
        from IPython.display import Image, Markdown, display
        from se363_experiment_a.data import repo_root
        from se363_experiment_b.analysis import final
        from se363_experiment_b.analysis.systems import ALL_IDS, load_systems
        from se363_experiment_b.runner import b0_config

        pd.set_option("display.max_columns", 40)
        pd.set_option("display.width", 200)
        ROOT = repo_root()
        OUT = final.final_dir(ROOT) / "comparison"
        TAB, FIG, MET = OUT / "tables", OUT / "figures", OUT / "metrics"
        for d in (TAB, FIG, MET):
            d.mkdir(parents=True, exist_ok=True)
        EV = b0_config(ROOT).evaluation
        FIGS = []

        def table(df, name, show=True):
            df.to_csv(TAB / f"{name}.csv", index=False)
            if show:
                display(df)

        def figure(paths, name, content, finding, width=760):
            FIGS.append({"name": name, "content": content, "finding": finding,
                         "files": {k: str(__import__("pathlib").Path(v).relative_to(OUT)) for k, v in paths.items()}})
            display(Image(filename=paths["png"], width=width))
            display(Markdown(f"*Nhận xét:* {finding}"))
        """),
        md("## 0. Nguồn gốc: frozen manifest, Model Selection Report, prediction và metric Test"),
        code("""
        PROV = final.provenance(ROOT)
        SEL = json.loads((final.final_dir(ROOT) / "model_selection_report.json").read_text())
        display(pd.DataFrame([{k: v for k, v in PROV.items() if k != "systems"}]).T.rename(columns={0: "value"}))
        display(pd.DataFrame(PROV["systems"]).T)
        assert SEL["decided_on"] == "dev" and SEL["test_seen"] is False
        assert PROV["test_systems"] == ["B00", "B03", "B06"] and PROV["selected"] == "B06"
        assert not any(s["reference_labels_loaded_for_prediction"] for s in PROV["systems"].values())
        print("Quy tắc chọn:", SEL["rule"])
        """),
        md("## 1. Dev: 11 cấu hình (eval-v3, 115 bài, 159 sự kiện tham chiếu)"),
        code("""
        SYS = load_systems(ROOT, ALL_IDS)
        DEV = final.dev_table(SYS)
        cols = ["experiment_id", "display", "family", "post_hoc", "typed_p", "typed_r", "typed_f1", "typed_f1_ci_low",
                "typed_f1_ci_high", "typed_macro_f1", "tp", "fp", "fn", "detection_f1", "participants_matched_f1",
                "participants_e2e_f1", "evidence_token_f1", "exact_grounding_rate", "event_count_mae",
                "zero_event_fp_rate", "article_failure_rate"]
        table(DEV[cols], "dev_11_configurations")
        """),
        code("""
        from se363_experiment_b.analysis.figures import family_bars
        fam = DEV.assign(family=[("repair" if e == "B05R" else f) for e, f in zip(DEV.experiment_id, DEV.family)])
        p = family_bars(fam, "typed_f1", FIG, "final01_dev_11_configurations",
                        "Dev: typed micro F1 của 11 cấu hình (CI95; B05R, B08, B09 là post-hoc)",
                        "typed event micro F1 (Dev)", lo="typed_f1_ci_low", hi="typed_f1_ci_high")
        figure(p, "final01_dev_11_configurations", "Typed F1 + CI95 trên Dev của 11 cấu hình",
               "B06 (0,496) là hệ cao nhất; B09 trùng hệt B06. Không hệ prompting nào vượt 0,32.")
        """),
        md("## 2. Model selection (chốt trên Dev, trước khi mở Test)"),
        code("""
        ranks = pd.DataFrame(SEL["prompting_ranking"] + SEL["fine_tuned_ranking"])
        display(ranks[["experiment_id", "experiment", "run_id", "dev_typed_event_micro_f1", "dev_typed_f1_ci95",
                       "dev_typed_event_macro_f1"]])
        display(pd.DataFrame([{"system": k, "role": v} for k, v in SEL["roles"].items()]))
        """),
        md("## 3. Test: ba hệ đã freeze (115 bài, 167 sự kiện tham chiếu, 20 bài không có sự kiện)"),
        code("""
        TEST = final.load_test(ROOT)
        DT = final.dev_test_table(SYS, TEST)
        T = DT[DT.split == "test"].reset_index(drop=True)
        table(T, "test_metrics_frozen_systems")
        p = final.prf_bars(T, FIG, "final03_test_prf", "Test: typed precision / recall / F1 (F1 kèm CI95)",
                           "điểm (Test, 115 bài, 167 sự kiện tham chiếu)")
        figure(p, "final03_test_prf", "Typed P/R/F1 trên Test của B00, B03, B06",
               f"B06 đạt typed F1 {T.typed_f1[2]:.3f} trên Test, so với {T.typed_f1[1]:.3f} (B03) và "
               f"{T.typed_f1[0]:.3f} (B00). Precision của B06 vẫn cao hơn recall.")
        """),
        md("## 4. Dev và Test: khả năng tổng quát hoá"),
        code("""
        table(DT, "dev_vs_test_frozen_systems", show=False)
        GEN = final.generalization(DT, ["typed_p", "typed_r", "typed_f1", "typed_macro_f1", "detection_f1",
                                        "participants_matched_f1", "participants_e2e_f1", "evidence_token_f1",
                                        "exact_grounding_rate", "event_count_mae", "zero_event_fp_rate"])
        table(GEN.pivot(index="metric", columns="experiment_id", values=["dev", "test", "test_minus_dev"]).reset_index(),
              "generalization_dev_to_test")
        """),
        code("""
        inside = []
        for e in final.TEST_SYSTEMS:
            dv = DT[(DT.split == "dev") & (DT.experiment_id == e)].iloc[0]
            ts = DT[(DT.split == "test") & (DT.experiment_id == e)].iloc[0]
            inside.append({"experiment_id": e, "dev_f1": dv.typed_f1, "dev_ci": [float(dv.typed_f1_ci_low), float(dv.typed_f1_ci_high)],
                           "test_f1": ts.typed_f1, "test_ci": [float(ts.typed_f1_ci_low), float(ts.typed_f1_ci_high)],
                           "test_inside_dev_ci": dv.typed_f1_ci_low <= ts.typed_f1 <= dv.typed_f1_ci_high,
                           "ci_overlap": max(dv.typed_f1_ci_low, ts.typed_f1_ci_low) <= min(dv.typed_f1_ci_high, ts.typed_f1_ci_high)})
        INSIDE = pd.DataFrame(inside)
        table(INSIDE, "test_inside_dev_ci")
        d = GEN[GEN.metric == "typed_f1"].set_index("experiment_id").test_minus_dev
        outside = [e for e, ok in zip(INSIDE.experiment_id, INSIDE.test_inside_dev_ci) if not ok]
        rank = lambda s: list(DT[DT.split == s].sort_values("typed_f1", ascending=False).experiment_id)
        p = final.dev_test_bars(DT, FIG, "final02_dev_vs_test")
        figure(p, "final02_dev_vs_test", "Typed F1 + CI95 trên Dev và Test của ba hệ",
               f"Typed F1 thay đổi từ Dev sang Test: B00 {d['B00']:+.3f}, B03 {d['B03']:+.3f}, B06 {d['B06']:+.3f}. "
               + ("Điểm Test nằm trong CI95 Dev của mọi hệ. " if not outside else
                  f"Điểm Test nằm ngoài CI95 Dev của: {', '.join(outside)} (CI Dev và CI Test vẫn chồng lấn). ")
               + ("Thứ hạng giữ nguyên." if rank("dev") == rank("test") else "Thứ hạng thay đổi."))
        """),
        md("""
        ## 5. Paired bootstrap trên Test (theo leakage group, 2.000 mẫu, seed 318)

        Cùng các group được lấy mẫu lại cho cả hai hệ trong mỗi lần lặp. `share_le_0` là chỉ báo mô tả, không phải
        p-value đã hiệu chỉnh cho nhiều phép so sánh. Hàng Dev được tính lại bằng cùng hàm trên bài Dev.
        """),
        code("""
        PAIRS = [("B06", "B00"), ("B06", "B03"), ("B03", "B00")]
        PT = final.paired({e: TEST[e]["rows"] for e in final.TEST_SYSTEMS}, PAIRS, EV.bootstrap_resamples,
                          EV.bootstrap_seed, "test")
        PD = final.paired({e: SYS[e].article_rows for e in final.TEST_SYSTEMS}, PAIRS, EV.bootstrap_resamples,
                          EV.bootstrap_seed, "dev")
        PB = pd.concat([PD, PT], ignore_index=True)
        table(PB, "paired_bootstrap_dev_test")
        p = final.delta_bars(PB, FIG, "final06_improvement_vs_baseline")
        t = PT[(PT.metric == "typed F1")].set_index("comparison")
        figure(p, "final06_improvement_vs_baseline", "ΔF1 so với B00 với CI paired, Dev và Test",
               f"Trên Test, B06 − B00 = {t.loc['B06 − B00','difference']:+.3f} "
               f"[{t.loc['B06 − B00','ci_low']:+.3f}; {t.loc['B06 − B00','ci_high']:+.3f}]; "
               f"B03 − B00 = {t.loc['B03 − B00','difference']:+.3f} "
               f"[{t.loc['B03 − B00','ci_low']:+.3f}; {t.loc['B03 − B00','ci_high']:+.3f}].")
        """),
        md("""
        ### 5b. Các so sánh của câu hỏi nghiên cứu (Dev, paired bootstrap)

        RQ1a: B02 − B01; RQ1b: B03 − B02; RQ2: B06 − B01 và B06 − B03; RQ3: B04 − B01; RQ4: B07 − B01. Chỉ B03 và B06
        có trên Test, nên các RQ còn lại chỉ được trả lời trên Dev.
        """),
        code("""
        RQ = {"RQ1a": ("B02", "B01"), "RQ1b": ("B03", "B02"), "RQ2 (cùng model)": ("B06", "B01"),
              "RQ2 (prompting tốt nhất)": ("B06", "B03"), "RQ3": ("B04", "B01"), "RQ4": ("B07", "B01")}
        RQD = final.paired({e: SYS[e].article_rows for e in ("B01", "B02", "B03", "B04", "B06", "B07")}, list(RQ.values()),
                           EV.bootstrap_resamples, EV.bootstrap_seed, "dev")
        RQD.insert(0, "question", [q for q in RQ for _ in range(2)])
        table(RQD, "research_question_comparisons_dev")
        """),
        md("## 6. Theo loại sự kiện (Test)"),
        code("""
        PTT = final.per_type({e: TEST[e]["metrics"] for e in final.TEST_SYSTEMS}, "test")
        PTD = final.per_type({e: SYS[e].metrics for e in final.TEST_SYSTEMS}, "dev")
        table(pd.concat([PTD, PTT], ignore_index=True), "per_event_type_dev_test", show=False)
        table(PTT, "per_event_type_test")
        from se363_experiment_b.analysis.figures import heatmap
        sup = PTT[PTT.experiment_id == "B06"].set_index("event_type").support
        mat = PTT.pivot(index="experiment_id", columns="event_type", values="f1")[list(final.TYPES)]
        mat.columns = [f"{c}\\n(n={int(sup[c])})" for c in final.TYPES]
        p = heatmap(mat, FIG, "final04_test_per_type_f1", "Test: typed F1 theo loại sự kiện (n = sự kiện tham chiếu)",
                    "loại sự kiện", "hệ thống", figsize=(9, 3.2), data=PTT)
        best = PTT[PTT.experiment_id == "B06"].set_index("event_type").f1
        top = mat.idxmax(axis=0)
        wins = [t for t, c in zip(final.TYPES, mat.columns) if top[c] == "B06"]
        figure(p, "final04_test_per_type_f1", "Typed F1 theo loại trên Test",
               f"B06 cao nhất ở {len(wins)}/6 loại trên Test. F1 của B06 thấp nhất ở `{best.idxmin()}` "
               f"({best.min():.2f}), cao nhất ở `{best.idxmax()}` ({best.max():.2f}).")
        """),
        md("## 7. Participant và evidence"),
        code("""
        M = {"participants_matched_f1": "participant F1\\n(trên cặp match)", "participants_e2e_f1": "participant F1\\n(end-to-end)",
             "evidence_token_f1": "evidence token F1\\n(trên cặp match)", "exact_grounding_rate": "evidence grounded\\nnguyên văn"}
        p = final.metric_panels(DT, M, FIG, "final05_participant_evidence", "Participant và evidence: Dev và Test")
        figure(p, "final05_participant_evidence", "Participant và evidence metrics của ba hệ, Dev và Test",
               "Grounding nguyên văn của B06: Dev "
               f"{DT[(DT.split=='dev')&(DT.experiment_id=='B06')].exact_grounding_rate.iloc[0]:.1%}, Test "
               f"{T.set_index('experiment_id').exact_grounding_rate['B06']:.1%}; B03 trên Test "
               f"{T.set_index('experiment_id').exact_grounding_rate['B03']:.1%}. Participant end-to-end phụ thuộc "
               "vào việc phát hiện đúng sự kiện.", width=900)
        """),
        md("## 8. Recall theo số sự kiện và độ dài bài (Test)"),
        code("""
        RB = pd.concat([final.recall_by({e: TEST[e]["rows"] for e in final.TEST_SYSTEMS}, k, "test")
                        for k in ("event_count_bin", "length_bin")], ignore_index=True)
        table(RB.pivot_table(index=["grouping", "group"], columns="experiment_id", values="recall").reset_index(),
              "test_recall_by_group")
        table(RB, "test_recall_by_group_long", show=False)
        """),
        md("## 9. Latency và chi phí"),
        code("""
        cost_t = json.loads((final.final_dir(ROOT) / "test_gpu_cost.json").read_text())
        lat = []
        for e in final.TEST_SYSTEMS:
            r = TEST[e]["run"]
            gen = r["timing"]["pass1"]["seconds"]
            lat.append({"experiment_id": e, "requests": r["requests"], "generation_seconds": gen,
                        "seconds_with_engine_start": r["seconds"], "seconds_per_article": round(gen / r["articles"], 3)})
        LAT = pd.DataFrame(lat)
        table(LAT, "test_latency")
        print("Hoá đơn Final Test (USD):", cost_t["vast_invoice_lines_usd"])
        COST = final.cost_record(ROOT)
        CT = final.cost_table(COST)
        table(CT, "experiment_b_cost")
        p = final.cost_bars(CT[["phase", "usd"]], FIG, "final07_experiment_b_cost")
        figure(p, "final07_experiment_b_cost", "Chi phí Vast.ai thực tế theo giai đoạn",
               f"Tổng {COST['credit_usd']['total_spent']:.3f} USD (credit {COST['credit_usd']['start']} → "
               f"{COST['credit_usd']['end']}), không nạp thêm; B05-R chiếm phần lớn do phí băng thông.")
        """),
        md("""
        ## 10. Vai trò của B05 gốc và các thực nghiệm post-hoc

        | Hệ | Vai trò | Dev typed F1 | Có trên Test? |
        |---|---|---|---|
        | B05 | ViT5 SFT theo phương án D2 đã duyệt; thất bại kỹ thuật (tokenizer), giữ nguyên làm kết quả chính thức | 0,000 | không (thua B06 theo quy tắc) |
        | B05R | Sửa tokenizer sau khi thấy Dev (post-hoc) | 0,303 | không: post-hoc, không phải ứng viên |
        | B08 | B06 trên chunk 1.024/200 (post-hoc, khám phá) | 0,444 | không |
        | B09 | B06 + pass phục hồi sự kiện (post-hoc, khám phá) | 0,496 (trùng B06) | không |

        Kết quả âm tính của B08/B09 chỉ áp dụng cho đúng cấu hình đã chạy; không bác bỏ chunking hay multi-pass nói chung.
        """),
        md("## 11. Kết luận và file tổng hợp"),
        code("""
        t = PT.set_index(["comparison", "metric"])
        SUMMARY = {
            "frozen_manifest_sha256": PROV["frozen_manifest_sha256"],
            "selected": "B06",
            "test": {e: {k: T.set_index("experiment_id").loc[e, k] for k in
                         ("typed_p", "typed_r", "typed_f1", "typed_f1_ci_low", "typed_f1_ci_high", "typed_macro_f1",
                          "detection_f1", "participants_e2e_f1", "exact_grounding_rate", "event_count_mae",
                          "zero_event_fp_rate", "tp", "fp", "fn")} for e in final.TEST_SYSTEMS},
            "dev": {e: {k: DEV.set_index("experiment_id").loc[e, k] for k in ("typed_f1", "typed_f1_ci_low", "typed_f1_ci_high")}
                    for e in DEV.experiment_id},
            "paired_test": {f"{c} | {m}": {"difference": r.difference, "ci95": [r.ci_low, r.ci_high], "share_le_0": r.share_le_0}
                            for (c, m), r in t.iterrows()},
            "test_inside_dev_ci": dict(zip(INSIDE.experiment_id, INSIDE.test_inside_dev_ci)),
            "cost_usd_total": COST["credit_usd"]["total_spent"],
            "reference_label_status": "LLM prelabels, not human-verified gold; one seed per configuration",
        }
        (MET / "final_comparison.json").write_text(json.dumps(SUMMARY, ensure_ascii=False, indent=2, default=float) + "\\n")
        (OUT / "figures_index.json").write_text(json.dumps(FIGS, ensure_ascii=False, indent=2) + "\\n")
        display(Markdown(
            f"- **Model được chọn: B06 refit.** Test typed F1 {SUMMARY['test']['B06']['typed_f1']:.3f} "
            f"[{SUMMARY['test']['B06']['typed_f1_ci_low']:.3f}; {SUMMARY['test']['B06']['typed_f1_ci_high']:.3f}].\\n"
            f"- B06 − B00 trên Test: {t.loc[('B06 − B00','typed F1'),'difference']:+.3f} "
            f"[{t.loc[('B06 − B00','typed F1'),'ci_low']:+.3f}; {t.loc[('B06 − B00','typed F1'),'ci_high']:+.3f}]; "
            f"B06 − B03: {t.loc[('B06 − B03','typed F1'),'difference']:+.3f} "
            f"[{t.loc[('B06 − B03','typed F1'),'ci_low']:+.3f}; {t.loc[('B06 − B03','typed F1'),'ci_high']:+.3f}].\\n"
            f"- Tổng chi phí Experiment B: {SUMMARY['cost_usd_total']:.3f} USD."))
        """),
    ]


if __name__ == "__main__":
    write(OUT, cells())
    print("wrote", OUT)
