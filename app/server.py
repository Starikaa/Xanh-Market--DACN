from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from aqp.config import list_product_types, load_app_config
from aqp.editmetrics import compute_edit_metrics
from aqp.llm import LLMConnectionError, LLMSchemaError
from aqp.normalize import parse_evidence_file, parse_evidence_text
from aqp.pipeline import QualityPipeline
from aqp.schemas import EditingMetrics, SuggestionDecision
from aqp.storage import Storage, export_evaluation_json, export_evaluation_xlsx

STATIC_DIR = Path(__file__).resolve().parent / "static"
BENCHMARK_DIR = ROOT_DIR / "benchmark" / "cases"

app_config = load_app_config()
storage = Storage(app_config.db_path)
pipeline = QualityPipeline(app_config)

app = FastAPI(
    title="Xanh Story Quality API",
    version="1.0.0",
    description="API đánh giá và hỗ trợ hiệu đính nội dung truyền thông nông sản",
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# --- Request Models ---
class AuthRequest(BaseModel):
    username: str
    password: str
    display_name: str = ""


class CreateArticleRequest(BaseModel):
    title: str = "Bài viết nông sản mới"
    product_type: str = "specialty_fruit"
    initial_text: str = ""


class UpdateArticleRequest(BaseModel):
    title: str | None = None
    product_type: str | None = None
    draft_text: str | None = None


class AddEvidenceTextRequest(BaseModel):
    filename: str = "evidence_nhap_tay.txt"
    raw_text: str


class EvaluateRequest(BaseModel):
    allow_empty_evidence: bool = False


class StepTextRequest(BaseModel):
    article_text: str


class EditSaveRequest(BaseModel):
    edited_text: str
    active_review_seconds: float


class DecisionRequest(BaseModel):
    target_type: Literal["claim", "checklist", "tone", "technical_term"]
    target_id: str
    decision: SuggestionDecision
    applied_text: str | None = None


# --- Auth Dependency ---
def get_current_user(authorization: str | None = Header(default=None)) -> dict[str, str]:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Vui lòng đăng nhập để tiếp tục.")
    token = authorization.removeprefix("Bearer ").strip()
    user = storage.get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn.")
    return user


# --- UI Entrypoint ---
@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


# --- Auth Routes ---
@app.post("/api/auth/register")
def register(payload: AuthRequest) -> dict[str, str]:
    try:
        return storage.register_user(payload.username, payload.password, payload.display_name)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/auth/login")
def login(payload: AuthRequest) -> dict[str, str]:
    try:
        return storage.login_user(payload.username, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@app.post("/api/auth/logout")
def logout(authorization: str | None = Header(default=None)) -> dict[str, bool]:
    if authorization and authorization.startswith("Bearer "):
        storage.logout_token(authorization.removeprefix("Bearer ").strip())
    return {"ok": True}


@app.get("/api/auth/me")
def me(user: dict[str, str] = Depends(get_current_user)) -> dict[str, str]:
    return user


# --- Metadata & Sample Benchmark Routes ---
@app.get("/api/meta/product-types")
def api_product_types() -> list[dict[str, str]]:
    return list_product_types()


@app.get("/api/meta/config")
def api_public_config() -> dict[str, Any]:
    return {
        "model": app_config.llm.model,
        "quant": app_config.llm.quant,
        "base_url": app_config.llm.base_url,
        "rubric_version": app_config.pipeline.rubric_version,
    }


@app.get("/api/meta/benchmark-samples")
def api_benchmark_samples() -> list[dict[str, Any]]:
    samples: list[dict[str, Any]] = []
    if not BENCHMARK_DIR.exists():
        return samples
    for case_dir in sorted(BENCHMARK_DIR.iterdir()):
        meta_path = case_dir / "meta.json"
        if case_dir.is_dir() and meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            samples.append({"sample_id": case_dir.name, **meta})
    return samples


# --- Article (Notebook) Routes ---
@app.get("/api/articles")
def api_list_articles(
    q: str = Query(default=""),
    user: dict[str, str] = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return storage.list_articles(user["user_id"], search=q)


@app.post("/api/articles")
def api_create_article(
    payload: CreateArticleRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    return storage.create_article(
        user_id=user["user_id"],
        title=payload.title,
        product_type=payload.product_type,
        initial_text=payload.initial_text,
    )


@app.post("/api/articles/from-sample/{sample_id}")
def api_create_from_sample(
    sample_id: str,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    case_dir = BENCHMARK_DIR / sample_id
    if not case_dir.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy ca mẫu Benchmark.")

    meta = json.loads((case_dir / "meta.json").read_text(encoding="utf-8"))
    article_text = (case_dir / "article.txt").read_text(encoding="utf-8").strip()
    ev_bytes = (case_dir / "evidence.json").read_bytes()
    records = parse_evidence_file("evidence.json", ev_bytes)

    detail = storage.create_article(
        user_id=user["user_id"],
        title=meta["title"],
        product_type=meta["product_type"],
        initial_text=article_text,
        case_id=meta.get("case_id"),
    )
    storage.add_evidence_source(
        article_id=detail["article_id"],
        user_id=user["user_id"],
        filename="evidence.json",
        file_type=".json",
        raw_bytes=ev_bytes,
        records=records,
    )
    return storage.get_article_detail(detail["article_id"], user["user_id"])


@app.get("/api/articles/{article_id}")
def api_get_article(
    article_id: str,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return storage.get_article_detail(article_id, user["user_id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.patch("/api/articles/{article_id}")
def api_update_article(
    article_id: str,
    payload: UpdateArticleRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return storage.update_article_meta(
            article_id=article_id,
            user_id=user["user_id"],
            title=payload.title,
            product_type=payload.product_type,
            draft_text=payload.draft_text,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/articles/{article_id}")
def api_delete_article(
    article_id: str,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, bool]:
    try:
        storage.delete_article(article_id, user["user_id"])
        return {"ok": True}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# --- Evidence Routes ---
@app.post("/api/articles/{article_id}/sources/upload")
async def api_upload_source(
    article_id: str,
    file: UploadFile = File(...),
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    raw_bytes = await file.read()
    filename = file.filename or "evidence.txt"
    try:
        records = parse_evidence_file(filename, raw_bytes)
        return storage.add_evidence_source(
            article_id=article_id,
            user_id=user["user_id"],
            filename=filename,
            file_type=Path(filename).suffix.lower() or ".txt",
            raw_bytes=raw_bytes,
            records=records,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/articles/{article_id}/sources/text")
def api_add_source_text(
    article_id: str,
    payload: AddEvidenceTextRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        records = parse_evidence_text(payload.raw_text)
        if not records:
            raise ValueError("Nội dung bằng chứng không được để trống.")
        return storage.add_evidence_source(
            article_id=article_id,
            user_id=user["user_id"],
            filename=payload.filename,
            file_type=".json" if payload.raw_text.strip().startswith(("[", "{")) else ".txt",
            raw_bytes=payload.raw_text.encode("utf-8"),
            records=records,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/articles/{article_id}/sources/{source_id}")
def api_delete_source(
    article_id: str,
    source_id: str,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, bool]:
    try:
        storage.delete_evidence_source(article_id, user["user_id"], source_id)
        return {"ok": True}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# --- Evaluation, Decisions, Edit & Export Routes ---
@app.post("/api/articles/{article_id}/evaluate")
def api_evaluate(
    article_id: str,
    payload: EvaluateRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        detail = storage.get_article_detail(article_id, user["user_id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    latest_version = detail["versions"][-1]
    evidence = storage.get_all_evidence_records(article_id, user["user_id"])

    try:
        evaluation = pipeline.run(
            article_text=latest_version["text"],
            evidence=evidence,
            product_type=detail["product_type"],
            case_id=detail["case_id"],
            session_id=detail["session_id"],
            article_version=latest_version["version"],
            allow_empty_evidence=payload.allow_empty_evidence,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if latest_version.get("editing_metrics"):
        evaluation = evaluation.model_copy(
            update={"editing": EditingMetrics.model_validate(latest_version["editing_metrics"])}
        )
    storage.save_evaluation(article_id, user["user_id"], evaluation)
    return evaluation.model_dump()


@app.post("/api/articles/{article_id}/evaluate/step1")
def api_evaluate_step1(
    article_id: str,
    payload: EvaluateRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        detail = storage.get_article_detail(article_id, user["user_id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    latest_version = detail["versions"][-1]
    evidence = storage.get_all_evidence_records(article_id, user["user_id"])

    try:
        evaluation = pipeline.run_step1_claims(
            article_text=latest_version["text"],
            evidence=evidence,
            product_type=detail["product_type"],
            case_id=detail["case_id"],
            session_id=detail["session_id"],
            article_version=latest_version["version"],
            allow_empty_evidence=payload.allow_empty_evidence,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if latest_version.get("editing_metrics"):
        evaluation = evaluation.model_copy(
            update={"editing": EditingMetrics.model_validate(latest_version["editing_metrics"])}
        )
    storage.save_evaluation(article_id, user["user_id"], evaluation)
    return evaluation.model_dump()


@app.post("/api/articles/{article_id}/evaluations/{evaluation_id}/step2")
def api_evaluate_step2(
    article_id: str,
    evaluation_id: str,
    payload: StepTextRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        evaluation = storage.get_evaluation(article_id, user["user_id"], evaluation_id)
        evidence = storage.get_all_evidence_records(article_id, user["user_id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        updated = pipeline.run_step2_completeness(
            evaluation=evaluation,
            article_text=payload.article_text,
            evidence=evidence,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMSchemaError as exc:
        raise HTTPException(status_code=502, detail=f"Đầu ra AI sai định dạng ở bước kiểm tra thông tin: {exc}") from exc
    except LLMConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    storage.update_evaluation_payload(article_id, user["user_id"], updated)
    return updated.model_dump()


@app.post("/api/articles/{article_id}/evaluations/{evaluation_id}/step3")
def api_evaluate_step3(
    article_id: str,
    evaluation_id: str,
    payload: StepTextRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        evaluation = storage.get_evaluation(article_id, user["user_id"], evaluation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    try:
        updated = pipeline.run_step3_tone(
            evaluation=evaluation,
            article_text=payload.article_text,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except LLMSchemaError as exc:
        raise HTTPException(status_code=502, detail=f"Đầu ra AI sai định dạng ở bước rà soát văn phong: {exc}") from exc
    except LLMConnectionError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    storage.update_evaluation_payload(article_id, user["user_id"], updated)
    return updated.model_dump()


@app.post("/api/articles/{article_id}/evaluations/{evaluation_id}/decisions")
def api_record_decision(
    article_id: str,
    evaluation_id: str,
    payload: DecisionRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        evaluation = storage.get_evaluation(article_id, user["user_id"], evaluation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    updated = False
    if payload.target_type == "claim":
        for claim in evaluation.claims:
            if claim.claim_id == payload.target_id and claim.suggestion is not None:
                claim.suggestion.user_decision = payload.decision
                if payload.applied_text is not None:
                    claim.suggestion.applied_text = payload.applied_text
                updated = True
                break
    elif payload.target_type == "checklist":
        for item in evaluation.completeness:
            if item.field_id == payload.target_id and item.suggestion is not None:
                item.suggestion.user_decision = payload.decision
                if payload.applied_text is not None:
                    item.suggestion.applied_text = payload.applied_text
                updated = True
                break
    elif payload.target_type == "tone":
        for tw in evaluation.tone_warnings:
            if tw.warning_id == payload.target_id and tw.suggestion is not None:
                tw.suggestion.user_decision = payload.decision
                if payload.applied_text is not None:
                    tw.suggestion.applied_text = payload.applied_text
                updated = True
                break
    elif payload.target_type == "technical_term":
        for idx, tn in enumerate(evaluation.technical_notes, start=1):
            nid = tn.note_id or f"TECH-{idx:03d}"
            if nid == payload.target_id or tn.term == payload.target_id:
                tn.user_decision = payload.decision
                if payload.applied_text is not None:
                    tn.applied_text = payload.applied_text
                updated = True
                break

    if not updated:
        raise HTTPException(status_code=404, detail="Không tìm thấy gợi ý tương ứng để cập nhật quyết định.")

    storage.update_evaluation_payload(article_id, user["user_id"], evaluation)
    return evaluation.model_dump()


@app.post("/api/articles/{article_id}/edit")
def api_save_edit(
    article_id: str,
    payload: EditSaveRequest,
    user: dict[str, str] = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        detail = storage.get_article_detail(article_id, user["user_id"])
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if not payload.edited_text.strip():
        raise HTTPException(status_code=400, detail="Nội dung sau hiệu đính không được để trống.")

    # So sánh bản hiệu đính với bản nháp AI gốc v1 theo Công thức (4) Mục 5.7.1
    initial_text = detail["versions"][0]["text"]
    current_text = detail["versions"][-1]["text"]

    # Nếu trùng hoàn toàn bản hiện tại -> ngoại lệ EX1 của UC-03 & Bảng 26
    if payload.edited_text.strip() == current_text.strip():
        metrics = compute_edit_metrics(
            initial_text=initial_text,
            edited_text=payload.edited_text,
            active_review_seconds=payload.active_review_seconds,
        )
        metrics = metrics.model_copy(update={"unchanged": True})
    else:
        metrics = compute_edit_metrics(
            initial_text=initial_text,
            edited_text=payload.edited_text,
            active_review_seconds=payload.active_review_seconds,
        )

    return storage.save_edited_version(
        article_id=article_id,
        user_id=user["user_id"],
        edited_text=payload.edited_text,
        metrics=metrics,
    )


@app.get("/api/articles/{article_id}/evaluations/{evaluation_id}/export")
def api_export_evaluation(
    article_id: str,
    evaluation_id: str,
    format: Literal["json", "xlsx", "xlsx_summary"] = Query(default="json"),
    active_review_seconds: float | None = Query(default=None),
    user: dict[str, str] = Depends(get_current_user),
) -> Response:
    try:
        detail = storage.get_article_detail(article_id, user["user_id"])
        evaluation = storage.get_evaluation(article_id, user["user_id"], evaluation_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    # Đảm bảo đối tượng editing (edit_ratio, word_edit_distance, active_review_seconds...) luôn có mặt khi xuất
    if evaluation.editing is None:
        versions = detail["versions"]
        matched_ver = next((v for v in versions if v["version"] == evaluation.article_version), versions[-1])
        if matched_ver.get("editing_metrics"):
            editing = EditingMetrics.model_validate(matched_ver["editing_metrics"])
        else:
            initial_text = versions[0]["text"]
            editing = compute_edit_metrics(
                initial_text=initial_text,
                edited_text=matched_ver["text"],
                active_review_seconds=active_review_seconds or 0.0,
            )
        evaluation = evaluation.model_copy(update={"editing": editing})

    if format == "json":
        body = export_evaluation_json(evaluation)
        return Response(
            content=body.encode("utf-8"),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{evaluation.case_id}_{evaluation.evaluation_id}.json"'},
        )

    is_summary = format == "xlsx_summary"
    xlsx_bytes = export_evaluation_xlsx(evaluation, summary_only=is_summary)
    suffix = "summary" if is_summary else "claims"
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{evaluation.case_id}_{evaluation.evaluation_id}_{suffix}.xlsx"'
        },
    )
