# Copyright 2026 NXP
#
# NXP Proprietary. This software is owned or controlled by NXP and may
# only be used strictly in accordance with the applicable license terms.
# By expressly accepting such terms or by downloading, installing,
# activating and/or otherwise using the software, you are agreeing that
# you have read, and that you agree to comply with and are bound by,
# such license terms.  If you do not agree to be bound by the applicable
# license terms, then you may not retain, install, activate or otherwise
# use the software.

"""kb_open_database_configuration tool - open the knowledge UI in a browser."""
import webbrowser

from fastmcp import FastMCP


def register_ui_tools(server: FastMCP, config) -> None:
    """Register ``kb_open_database_configuration`` on *server*.

    The tool only opens the UI front end in the default web browser. It never
    starts or stops the HTTP backend; that is controlled by
    ``settings.ui_server.enabled`` in the configuration.
    """

    @server.tool()
    def kb_open_database_configuration() -> dict:
        """Open the knowledge base database configuration UI in the default browser.

        This does NOT start the UI server. The backend must already be running
        (``settings.ui_server.enabled: true``); if it is not reachable, the
        browser is not opened and an explanatory message is returned.

        Returns:
            Dict with keys ``opened`` (bool), ``url`` and ``message``.
        """
        # Imported lazily to avoid a circular import at module load time.
        from nxp.mcp.knowledge.server.ui_backend import _probe_knowledge_ui

        ui = config.settings.ui_server
        if not ui.enabled:
            return {
                "opened": False,
                "url": None,
                "message": "UI is disabled (settings.ui_server.enabled is false).",
            }
        if getattr(ui, "shared_http", False):
            return {
                "opened": False,
                "url": None,
                "message": "UI is served on the MCP HTTP host/port at /ui/; "
                           "open it using the address of the MCP HTTP server.",
            }

        url = f"http://{ui.host}:{ui.port}/ui/"
        if _probe_knowledge_ui(ui.host, int(ui.port)) is None:
            return {
                "opened": False,
                "url": url,
                "message": "UI server is not reachable; it was not started by this tool.",
            }
        opened = bool(webbrowser.open(url))
        return {
            "opened": opened,
            "url": url,
            "message": "Opened in the default browser." if opened
                       else "Could not launch a browser; open the URL manually.",
        }
