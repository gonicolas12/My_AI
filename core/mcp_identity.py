"""
Identité de My_AI auprès des services qu'il relie par MCP

Deux endroits la portent :
- la poignée de main MCP (initialize → clientInfo), à chaque connexion, locale ou
  distante : nom, titre, version, site et logo ;
- l'inscription OAuth d'un serveur distant (RFC 7591) : client_name, client_uri et
  logo_uri, que le serveur d'autorisation peut montrer sur sa page d'accord.

Sans clientInfo, le SDK présentait My_AI comme « mcp 0.1.0 ». Chaque service décide
ensuite de ce qu'il montre de cette identité : Notion, par exemple, note « MCP » dans
l'historique d'une page pour tout outil qu'il ne reconnaît pas, quelle que soit
l'identité envoyée (vérifié le 03/12/2026 sur une page test).
"""

from typing import Any, Dict

NAME = "My_AI"
WEBSITE = "https://github.com/gonicolas12/My_AI"
# Logo de l'appli (PNG 256 × 256, celui de la fenêtre) servi par le dépôt public :
# logo_uri demande une adresse https, et une adresse plutôt qu'une image data: garde
# l'inscription et la poignée de main légères
LOGO_PATH = "interfaces/desktop/assets/my_ai.png"
LOGO = f"https://raw.githubusercontent.com/gonicolas12/My_AI/main/{LOGO_PATH}"
LOGO_SIZE = "256x256"


def version() -> str:
    """Version de My_AI (ai.version de config.yaml)."""
    try:
        from core.config import get_config  # pylint: disable=import-outside-toplevel
        return str(get_config().get("ai.version") or "0")
    except Exception:  # pylint: disable=broad-except
        return "0"


def client_info() -> Any:
    """clientInfo de la poignée de main MCP (types.Implementation du SDK)."""
    from mcp import types  # pylint: disable=import-outside-toplevel
    return types.Implementation(
        name=NAME, title=NAME, version=version(), websiteUrl=WEBSITE,
        icons=[types.Icon(src=LOGO, mimeType="image/png", sizes=[LOGO_SIZE])],
    )


def oauth_metadata() -> Dict[str, str]:
    """Champs d'identité de l'inscription OAuth (OAuthClientMetadata)."""
    return {"client_name": NAME, "client_uri": WEBSITE, "logo_uri": LOGO}
