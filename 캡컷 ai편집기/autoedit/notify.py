"""완료 알림 — 카카오톡 '나에게 보내기'.

설정은 DATA_DIR/kakao.json 에만 저장한다 (REST 키·refresh_token). settings.json 과 분리해 화면 초기화(/api/init)에
토큰이 섞여 나가지 않게 한다. 키가 없으면 조용히 건너뛴다(드라이런) — 편집은 멈추지 않는다.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, Optional

from .utils import logger

AUTH = "https://kauth.kakao.com/oauth"
KAPI = "https://kapi.kakao.com"
REDIRECT = "https://localhost"
TEXT_LIMIT = 190   # 카카오 text 템플릿 안전 길이

_FILE: Optional[Path] = None


def set_store(path: Path) -> None:
    global _FILE
    _FILE = path


def _load() -> Dict[str, str]:
    if _FILE and _FILE.exists():
        try:
            return json.loads(_FILE.read_text(encoding="utf-8-sig"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _post(url: str, data: Dict[str, str], headers: Optional[Dict[str, str]] = None):
    """폼 POST → (status, json). 표준 라이브러리만 쓴다 (엔진에 바깥 HTTP 패키지가 없다)."""
    body = urllib.parse.urlencode(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/x-www-form-urlencoded", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8") or "{}")
        except Exception:  # noqa: BLE001
            return e.code, {"error": str(e)}


def _save(d: Dict[str, str]) -> None:
    if _FILE:
        _FILE.parent.mkdir(parents=True, exist_ok=True)
        _FILE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def import_from_env(env_file: Optional[Path]) -> bool:
    """개발 PC 편의: 저장소의 .env 에 이미 카카오 키·토큰이 있으면 1회 가져온다."""
    if _load().get("refresh_token") or not env_file or not env_file.exists():
        return False
    kv: Dict[str, str] = {}
    for ln in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        if "=" in ln and not ln.strip().startswith("#"):
            k, v = ln.split("=", 1)
            kv[k.strip()] = v.strip().strip('"').strip("'")
    if kv.get("KAKAO_REST_API_KEY") and kv.get("KAKAO_REFRESH_TOKEN"):
        _save({"rest_key": kv["KAKAO_REST_API_KEY"], "refresh_token": kv["KAKAO_REFRESH_TOKEN"],
               "client_secret": kv.get("KAKAO_CLIENT_SECRET", "")})
        logger.info("카카오 알림: 저장소 .env 의 키를 가져왔습니다")
        return True
    return False


def status() -> Dict[str, object]:
    d = _load()
    return {"connected": bool(d.get("rest_key") and d.get("refresh_token")), "has_key": bool(d.get("rest_key")),
            "last_sent": d.get("last_sent", ""), "last_error": d.get("last_error", "")}


def set_rest_key(rest_key: str, client_secret: str = "") -> str:
    """REST 키 저장 → 사용자가 브라우저에서 열 로그인 주소를 돌려준다."""
    d = _load()
    d["rest_key"] = rest_key.strip()
    if client_secret:
        d["client_secret"] = client_secret.strip()
    d.pop("refresh_token", None)
    d.pop("access_token", None)
    _save(d)
    return f"{AUTH}/authorize?client_id={d['rest_key']}&redirect_uri={REDIRECT}&response_type=code&scope=talk_message"


def exchange_code(code_or_url: str) -> bool:
    """로그인 뒤 주소창의 code= 값(또는 주소 전체)을 받아 refresh_token 을 발급받는다."""
    d = _load()
    code = code_or_url.strip()
    if "code=" in code:
        code = code.split("code=", 1)[1].split("&", 1)[0]
    data = {"grant_type": "authorization_code", "client_id": d.get("rest_key", ""), "redirect_uri": REDIRECT, "code": code}
    if d.get("client_secret"):
        data["client_secret"] = d["client_secret"]
    _, j = _post(f"{AUTH}/token", data)
    if "refresh_token" not in j:
        d["last_error"] = str(j.get("error_description") or j)[:200]
        _save(d)
        return False
    d.update({"refresh_token": j["refresh_token"], "access_token": j.get("access_token", ""),
              "exp": time.time() + max(int(j.get("expires_in", 0)) - 60, 0), "last_error": ""})
    _save(d)
    return True


def disconnect() -> None:
    _save({})


def _access_token() -> Optional[str]:
    d = _load()
    if d.get("access_token") and float(d.get("exp", 0)) > time.time():
        return d["access_token"]
    if not (d.get("rest_key") and d.get("refresh_token")):
        return None
    data = {"grant_type": "refresh_token", "client_id": d["rest_key"], "refresh_token": d["refresh_token"]}
    if d.get("client_secret"):
        data["client_secret"] = d["client_secret"]
    _, j = _post(f"{AUTH}/token", data)
    if "access_token" not in j:
        d["last_error"] = str(j.get("error_description") or j)[:200]
        _save(d)
        return None
    d["access_token"] = j["access_token"]
    d["exp"] = time.time() + max(int(j.get("expires_in", 0)) - 60, 0)
    if j.get("refresh_token"):
        d["refresh_token"] = j["refresh_token"]
    _save(d)
    return d["access_token"]


def _chunks(text: str, n: int = TEXT_LIMIT):
    out, buf = [], ""
    for line in text.split("\n"):
        while len(line) > n:
            if buf:
                out.append(buf); buf = ""
            out.append(line[:n]); line = line[n:]
        if len(buf) + len(line) + 1 > n and buf:
            out.append(buf); buf = ""
        buf = (buf + "\n" + line) if buf else line
    if buf:
        out.append(buf)
    return out


def send_to_me(text: str) -> bool:
    """카카오톡 '나에게 보내기'. 연결 안 돼 있으면 False (드라이런)."""
    token = _access_token()
    if not token:
        logger.info("카카오 알림: 연결 안 됨 → 건너뜀")
        return False
    parts = _chunks(text)
    for i, part in enumerate(parts, 1):
        tag = f"({i}/{len(parts)})\n" if len(parts) > 1 else ""
        tmpl = {"object_type": "text", "text": tag + part, "link": {"web_url": "https://github.com/kojinsik112-byte/edge-company"}}
        status, j = _post(f"{KAPI}/v2/api/talk/memo/default/send", {"template_object": json.dumps(tmpl, ensure_ascii=False)},
                          {"Authorization": f"Bearer {token}"})
        if status != 200:
            d = _load(); d["last_error"] = f"{status} {str(j)[:150]}"; _save(d)
            logger.warning("카카오 알림 실패: %s %s", status, str(j)[:150])
            return False
        time.sleep(0.4)
    d = _load(); d["last_sent"] = time.strftime("%Y-%m-%d %H:%M"); d["last_error"] = ""; _save(d)
    return True
