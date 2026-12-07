"""LLM provider configuration, credential storage and connection tests."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import decrypt_secrets, encrypt_secrets, mask_secret
from app.llm.provider_registry import PROVIDER_CLASSES, build_provider, resolve_api_key
from app.models.base import utcnow
from app.models.project import AppSetting
from app.models.provider import LLMProvider, ModelConfiguration
from app.services.audit_service import audit

# List prices (USD per million tokens) used to *estimate* cost. Users can edit them.
DEFAULT_PRICING = {
    "anthropic": {
        "claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
        "claude-fable-5-2": (8.0, 40.0),
    },
}


class ProviderConfigError(Exception):
    pass


def provider_to_dict(row: LLMProvider) -> dict[str, Any]:
    key, source = resolve_api_key(row)
    cls = PROVIDER_CLASSES.get(row.provider_type)
    return {
        "id": row.id, "name": row.name, "provider_type": row.provider_type, "base_url": row.base_url,
        "config": row.config or {}, "default_model": row.default_model, "enabled": row.enabled, "status": row.status,
        "last_checked_at": row.last_checked_at, "last_error": row.last_error, "available_models": row.available_models or [],
        "credential_env_var": row.credential_env_var,
        "has_credentials": key is not None, "credential_source": source,
        "credential_hint": mask_secret(key) if source == "stored" else None,  # never the key itself
        "capabilities": cls.capabilities.as_dict() if cls else {},
        "requires_api_key": cls.requires_api_key if cls else True,
        "display_name": cls.display_name if cls else row.provider_type,
        "created_at": row.created_at, "updated_at": row.updated_at,
    }


def save_provider(db: Session, row: LLMProvider | None, data: dict[str, Any], *, actor_type: str = "user") -> LLMProvider:
    ptype = data.get("provider_type") or (row.provider_type if row else None)
    if ptype not in PROVIDER_CLASSES:
        raise ProviderConfigError(f"Unknown provider type '{ptype}'")
    created = row is None
    if row is None:
        if db.scalars(select(LLMProvider).where(LLMProvider.name == data["name"])).first():
            raise ProviderConfigError(f"A provider named '{data['name']}' already exists")
        row = LLMProvider(name=data["name"], provider_type=ptype)
        db.add(row)
    for key in ("name", "base_url", "default_model", "enabled", "credential_env_var"):
        if key in data and data[key] is not None:
            setattr(row, key, data[key] or None if key in ("base_url", "credential_env_var") else data[key])
    if data.get("config") is not None:
        row.config = {**(row.config or {}), **data["config"]}
    if data.get("api_key"):
        secrets = decrypt_secrets(row.encrypted_credentials)
        secrets["api_key"] = data["api_key"].strip()
        row.encrypted_credentials = encrypt_secrets(secrets)
    if data.get("clear_api_key"):
        row.encrypted_credentials = None
    db.flush()
    for model, (inp, out) in DEFAULT_PRICING.get(ptype, {}).items():
        if not db.scalars(select(ModelConfiguration).where(ModelConfiguration.provider_id == row.id,
                                                           ModelConfiguration.model_name == model)).first():
            db.add(ModelConfiguration(provider_id=row.id, model_name=model, input_price_per_mtok=inp, output_price_per_mtok=out))
    audit(db, "provider.created" if created else "provider.updated", actor_type=actor_type, target_type="provider", target_id=row.id,
          detail={"name": row.name, "type": ptype, "api_key_changed": bool(data.get("api_key"))})
    return row


def test_provider(db: Session, row: LLMProvider) -> dict[str, Any]:
    try:
        provider = build_provider(row)
        health = provider.health_check()
    except Exception as exc:  # noqa: BLE001 - report every failure to the user
        health = None
        message = f"{type(exc).__name__}: {exc}"
    row.last_checked_at = utcnow()
    if health is None:
        row.status, row.last_error = "error", message
        return {"ok": False, "message": message, "models": []}
    row.status = "available" if health.ok else "unavailable"
    row.last_error = None if health.ok else health.message
    if health.ok and health.models:
        row.available_models = health.models[:500]
    return {"ok": health.ok, "message": health.message, "latency_ms": health.latency_ms, "models": health.models[:500]}


def set_default_provider(db: Session, provider_id: str) -> None:
    s = db.get(AppSetting, "default_provider_id")
    if s is None:
        db.add(AppSetting(key="default_provider_id", value=provider_id))
    else:
        s.value = provider_id


def get_default_provider_id(db: Session) -> str | None:
    s = db.get(AppSetting, "default_provider_id")
    return s.value if s else None
