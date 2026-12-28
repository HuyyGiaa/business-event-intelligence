"""Write the per-experiment report notebooks (B00-B07, B05R, post-hoc B08/B09) into experiments/notebooks/experiment_b/.

They follow the section layout of the Experiment A notebooks but are read-only: the Experiment B runs were executed
with ``se363-exp-b run`` (Vast.ai GPU) and are only read here. Execute with ``se363-exp-b report-notebooks``."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from nbbuild import code, md, write  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "experiments/notebooks/experiment_b"

NAMES = {
    "B00": ("B00_zero_shot_reuse", "Qwen3-4B zero-shot (B0 Phase 3.18, dùng lại)", "prompting"),
    "B01": ("B01_zero_shot_low_temp", "Qwen3-4B zero-shot, temperature thấp", "prompting"),
    "B02": ("B02_fewshot_fixed", "Qwen3-4B few-shot, demo cố định", "prompting"),
    "B03": ("B03_fewshot_retrieval", "Qwen3-4B few-shot, demo truy hồi", "prompting"),
    "B04": ("B04_ner_assisted", "Qwen3-4B zero-shot + candidate COMPANY từ A06", "prompting"),
    "B05": ("B05_vit5_sft", "ViT5-base SFT (D2 tokenizer)", "sft"),
    "B05R": ("B05R_vit5_sft_repair", "ViT5-base SFT repair (D2-R, post-hoc)", "sft"),
    "B06": ("B06_qwen3_qlora", "Qwen3-4B QLoRA SFT", "sft"),
    "B07": ("B07_evidence_first", "Qwen3-4B evidence-first (2 pass)", "prompting"),
    "B08": ("B08_chunk_based_qlora", "B06 refit trên chunk 1.024/200 token (post-hoc)", "posthoc"),
    "B09": ("B09_missing_event_recovery", "B06 refit + pass phục hồi sự kiện bị bỏ sót (post-hoc)", "posthoc"),
    "BX01": (
        "BX01_hybrid_event_verification",
        "B06 refit + ứng viên B03 được Qwen3-4B kiểm chứng (extension)",
        "extension",
    ),
    "BX02": (
        "BX02_event_type_conditioned_qlora",
        "QLoRA theo từng loại sự kiện, tiếp tục từ adapter B06 inner (extension)",
        "extension",
    ),
}

COMMAND = {
    "B00": "Không có lệnh chạy riêng: B00 trỏ tới run B0 của Phase 3.18 (`import_record.json`), digest được kiểm tra lại khi đọc.",
    "B05R": "`uv run --locked --extra gpu se363-exp-b run B05R --profile full` (Vast.ai), rồi `se363-exp-b score-posthoc B05R`.",
    "B08": "`vast/03_run_task.sh B08` trên Vast.ai: `se363-exp-b run B08 --profile gpu_smoke`, rồi `--profile full` (môi trường vLLM); CPU preflight: `se363-exp-b posthoc-preflight B08`.",
    "BX01": "`vast/03_run_task.sh BX01` trên Vast.ai: `se363-exp-b run BX01 --profile gpu_smoke`, rồi `--profile full` (môi trường vLLM); CPU preflight: `se363-exp-b extension-preflight`.",
    "BX02": "`vast/03_run_task.sh BX02` trên Vast.ai: `se363-exp-b run BX02 --profile gpu_smoke`, rồi `--profile full` (môi trường train; sinh Dev bằng vLLM trong subprocess); CPU preflight: `se363-exp-b extension-preflight`.",
    "B09": "`vast/03_run_task.sh B09` trên Vast.ai: `se363-exp-b run B09 --profile gpu_smoke`, rồi `--profile full` (môi trường vLLM); CPU preflight: `se363-exp-b posthoc-preflight B09`.",
}


def cells(eid: str) -> list:
    stem, title, kind = NAMES[eid]
    cmd = COMMAND.get(
        eid,
        f"`uv run --locked --extra gpu se363-exp-b run {eid} --profile full` (Vast.ai, xem `experiments/experiment_b/vast/`)"
        + (", rồi `se363-exp-b score-pair`" if eid in ("B05", "B06") else ""),
    )
    out = [
        md(f"""
        # {eid} — {title}

        Experiment B, Business Event Extraction: Dev, 115 bài. Notebook này **chỉ đọc** run chính thức đã được ghi lại,
        không train, không inference, không ghi vào thư mục run. Lý do: các run của Experiment B được chạy bằng CLI trên
        GPU thuê, không chạy từ notebook. Mọi con số dưới đây được đọc từ file của run.

        **Lệnh đã tạo ra run:** {cmd}

        Reference do owner gán và duyệt (một annotator, chưa đo agreement; đính chính 2026-12-28). **Test chưa được mở.**
        """),
        code(f"""
        import pandas as pd
        from IPython.display import Markdown, display
        from se363_experiment_a.data import repo_root
        from se363_experiment_b.analysis import report
        pd.set_option("display.max_colwidth", 120)
        ROOT = repo_root()
        EID = "{eid}"
        system, cfg = report.load(ROOT, EID)
        """),
        md("## 1–4. Mục tiêu, câu hỏi nghiên cứu, kiến trúc, run được dùng"),
        code("display(report.describe(system, cfg, ROOT))"),
        md("## 5. Cấu hình (file TOML của thực nghiệm; giá trị thực tế của run nằm trong `config.json` của run)"),
        code("display(report.configuration(cfg))"),
        md("## 6. Dữ liệu (manifest của run)"),
        code("display(report.dataset(system))"),
    ]
    if kind == "sft":
        out += [
            md("""
            ## 9. Training

            Model được chọn theo loss trên inner-val (tách theo nhóm từ Train), sau đó refit trên 920 bài Train với số
            epoch bằng best epoch. Max 30 epoch, patience 4.
            """),
            code("""
            tab, hist = report.training(system)
            display(tab)
            display(hist)
            report.training_chart(system, hist);
            """),
        ]
    elif kind == "posthoc":
        out += [
            md("""
            ## 7–8. Thực nghiệm post-hoc và chẩn đoán của run

            **Thực nghiệm khám phá post-hoc**, đề xuất sau khi đã phân tích kết quả Dev và được owner duyệt ngày 2026-12-28.
            Một cấu hình duy nhất, không tìm hyperparameter, không thêm seed. Adapter B06 refit chính thức được dùng tại chỗ
            (kiểm tra digest), không train lại, không sao chép.
            """),
            code("""
            s = system.summary
            keys = ["chunks", "finish_reasons", "tokens", "timing", "engine_load_seconds", "merge", "recovery", "adapter"]
            display(pd.DataFrame([{"item": k, "value": str(s.get(k))} for k in keys if s.get(k) is not None]))
            """),
            md("## 9. Training\n\nKhông áp dụng: dùng lại adapter B06 refit, không train."),
        ]
    elif kind == "extension":
        out += [
            md("""
            ## 7–8. Thực nghiệm mở rộng (exploratory) và chẩn đoán của run

            **Experiment B Extension**, owner duyệt ngày 2026-12-28, chạy **sau** Final Test: chỉ Train và Dev, một cấu
            hình, một seed, không tìm hyperparameter. Không thay đổi lựa chọn mô hình chính thức (B06 refit), frozen
            manifest hay kết quả Test. Không dùng nhãn Dev ở bước nào trước khi chấm.
            """),
            code("""
            s = system.summary
            keys = ["candidates", "requests", "timing", "engine_load_seconds", "generation", "init_adapter", "artifact_verification", "gpu_release"]
            display(pd.DataFrame([{"item": k, "value": str(s.get(k))[:600]} for k in keys if s.get(k) is not None]))
            """),
        ]
        if eid == "BX02":
            out += [
                md("""
                ## 9. Training

                Khởi tạo từ adapter B06 inner (chỉ học inner-train), nên inner-val chưa được adapter thấy và dùng cho early
                stopping. Tối đa 2 epoch, patience 1, lr 1e-4, LoRA giống B06. Epoch 0 là loss inner-val của adapter khởi
                tạo, chỉ để so sánh, không phải checkpoint được chọn.
                """),
                code("""
                tab, hist = report.training(system)
                display(tab)
                display(hist)
                report.training_chart(system, hist);
                """),
            ]
        else:
            out += [md("## 9. Training\n\nKhông áp dụng: verifier là Qwen3-4B gốc, không adapter, không train.")]
    else:
        out += [md("## 9. Training\n\nKhông áp dụng: phương pháp prompting, không train.")]
    out += [
        md("## 10. Đánh giá trên Dev (evaluator eval-v3, không chỉnh sửa)"),
        code("display(report.headline(system))\ndisplay(report.per_type(system))"),
        md("## 11. Trực quan hoá"),
        code("report.per_type_chart(system);"),
        md("## 12. Artifact của run"),
        code("display(report.artifacts(system, ROOT))"),
        md("## 13. Tóm tắt"),
        code("display(Markdown(report.summary(system)))"),
        md("""
        ## 14. Final evaluation (Test)

        Chưa thực hiện. Tập Test vẫn khoá và chỉ được mở khi owner duyệt. Notebook này không đọc Test.
        """),
    ]
    if kind == "extension":
        out[-1] = md("""
        ## 14. Final evaluation (Test)

        Không áp dụng: thực nghiệm mở rộng chỉ dùng Train và Dev. Test đã được dùng một lần cho Final Test (B00, B03,
        B06 refit) và không được mở lại.
        """)
        out.insert(
            -1,
            md("""
        ### So sánh với B06

        So sánh với B06 refit và B06 inner (paired bootstrap, phân tích lỗi) nằm ở
        `experiments/notebooks/error_analysis/experiment_b/07_extension_bx01_bx02.ipynb`.
        """),
        )
    if kind == "posthoc":
        out.insert(
            -1,
            md("""
        ### So sánh với B06

        So sánh trực tiếp với B06 (paired bootstrap, FN phục hồi, FP mới, recall theo nhóm) nằm ở
        `experiments/notebooks/error_analysis/experiment_b/06_posthoc_b08_b09.ipynb`.
        """),
        )
    if eid == "B05":
        out.insert(
            -1,
            md("""
        ### Ghi chú về B05

        Typed F1 bằng 0 do lỗi kỹ thuật đã được kiểm chứng: 22 token mới được khởi tạo giống hệt nhau, cộng với weight
        tying, khiến model không sinh được `{`. Xem B05R và `experiments/experiment_b/docs/EXPERIMENT_B_DEV_RESULTS_vi.md` §9.
        Kết quả gốc này được giữ nguyên.
        """),
        )
    return out


if __name__ == "__main__":
    for eid, (stem, _, _) in NAMES.items():
        write(OUT / f"{stem}.ipynb", cells(eid))
        print("wrote", OUT / f"{stem}.ipynb")
