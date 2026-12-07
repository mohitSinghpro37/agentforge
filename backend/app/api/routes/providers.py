from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from app.api.deps import DB, bad_request, get_or_404
from app.llm.provider_registry import build_provider, provider_type_catalog
from app.models.agent import Agent, AgentConfiguration
from app.models.provider import LLMProvider, ModelConfiguration
from app.schemas import ModelConfigIn, ModelConfigOut, ProviderCreate, ProviderUpdate
from app.services import provider_service
from app.services.audit_service import audit

router = APIRouter(prefix="/api/providers", tags=["providers"])


@router.get("/types")
def provider_types() -> list[dict]:
    return provider_type_catalog()


@router.get("")
def list_providers(db: DB) -> dict:
    rows = db.scalars(select(LLMProvider).order_by(LLMProvider.created_at)).all()
    return {"default_provider_id": provider_service.get_default_provider_id(db),
            "providers": [provider_service.provider_to_dict(r) for r in rows]}


@router.post("", status_code=201)
def create_provider(body: ProviderCreate, db: DB) -> dict:
    try:
        row = provider_service.save_provider(db, None, body.model_dump())
    except provider_service.ProviderConfigError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return provider_service.provider_to_dict(row)


@router.get("/{provider_id}")
def get_provider(provider_id: str, db: DB) -> dict:
    return provider_service.provider_to_dict(get_or_404(db, LLMProvider, provider_id, "Provider"))


@router.patch("/{provider_id}")
def update_provider(provider_id: str, body: ProviderUpdate, db: DB) -> dict:
    row = get_or_404(db, LLMProvider, provider_id, "Provider")
    try:
        provider_service.save_provider(db, row, body.model_dump(exclude_unset=True))
    except provider_service.ProviderConfigError as exc:
        raise bad_request(exc) from exc
    db.commit()
    return provider_service.provider_to_dict(row)


@router.delete("/{provider_id}", status_code=204)
def delete_provider(provider_id: str, db: DB) -> None:
    row = get_or_404(db, LLMProvider, provider_id, "Provider")
    used = (db.scalar(select(func.count()).select_from(Agent).where(Agent.provider_id == row.id)) or 0) + \
        (db.scalar(select(func.count()).select_from(AgentConfiguration).where(AgentConfiguration.provider_id == row.id)) or 0)
    if used:
        raise HTTPException(409, f"Provider is used by {used} agent configuration(s); reassign them first")
    if provider_service.get_default_provider_id(db) == row.id:
        raise HTTPException(409, "Cannot delete the default provider")
    audit(db, "provider.deleted", actor_type="user", target_type="provider", target_id=row.id, detail={"name": row.name})
    db.delete(row)
    db.commit()


@router.post("/{provider_id}/test")
def test_connection(provider_id: str, db: DB) -> dict:
    row = get_or_404(db, LLMProvider, provider_id, "Provider")
    result = provider_service.test_provider(db, row)
    audit(db, "provider.tested", actor_type="user", target_type="provider", target_id=row.id, detail={"ok": result["ok"]})
    db.commit()
    return result


@router.get("/{provider_id}/models")
def list_models(provider_id: str, db: DB) -> dict:
    row = get_or_404(db, LLMProvider, provider_id, "Provider")
    try:
        models = build_provider(row).list_models()
        error = None
    except Exception as exc:  # noqa: BLE001
        models, error = row.available_models or [], f"{type(exc).__name__}: {exc}"
    configs = db.scalars(select(ModelConfiguration).where(ModelConfiguration.provider_id == row.id)).all()
    return {"models": models, "error": error, "configured": [ModelConfigOut.model_validate(c).model_dump() for c in configs]}


@router.put("/{provider_id}/models")
def upsert_model_config(provider_id: str, body: ModelConfigIn, db: DB) -> ModelConfigOut:
    get_or_404(db, LLMProvider, provider_id, "Provider")
    row = db.scalars(select(ModelConfiguration).where(ModelConfiguration.provider_id == provider_id,
                                                      ModelConfiguration.model_name == body.model_name)).first()
    if row is None:
        row = ModelConfiguration(provider_id=provider_id, model_name=body.model_name)
        db.add(row)
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    db.commit()
    return ModelConfigOut.model_validate(row)


@router.post("/{provider_id}/default")
def make_default(provider_id: str, db: DB) -> dict[str, str]:
    get_or_404(db, LLMProvider, provider_id, "Provider")
    provider_service.set_default_provider(db, provider_id)
    audit(db, "provider.default_changed", actor_type="user", target_type="provider", target_id=provider_id)
    db.commit()
    return {"default_provider_id": provider_id}
