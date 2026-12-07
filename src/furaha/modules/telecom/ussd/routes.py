import json
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from furaha.core.database import get_db
from furaha.modules.telecom.ussd.handler import UssdHandler
from furaha.modules.telecom.ussd.menu_service import UssdMenuService as Menu

router = APIRouter()
handler = UssdHandler()


def _callback_fields(body: bytes, content_type: str) -> dict[str, str]:
    if "application/json" in content_type.lower():
        try:
            data = json.loads(body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
        return data if isinstance(data, dict) else {}
    try:
        parsed = parse_qs(body.decode("utf-8"), keep_blank_values=True, max_num_fields=20)
    except (UnicodeDecodeError, ValueError):
        return {}
    return {key: values[-1] for key, values in parsed.items() if values}


@router.post("/api/telecom/ussd", response_class=PlainTextResponse)
async def ussd_callback(
    request: Request,
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    fields = _callback_fields(await request.body(), request.headers.get("content-type", ""))
    required = ("sessionId", "serviceCode", "phoneNumber", "text")
    if any(not isinstance(fields.get(name), str) for name in required):
        return PlainTextResponse(Menu.end("Invalid USSD callback."))
    response = await run_in_threadpool(
        handler.handle,
        db,
        fields["sessionId"],
        fields["serviceCode"],
        fields["phoneNumber"],
        fields["text"],
    )
    return PlainTextResponse(response)
