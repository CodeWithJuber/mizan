"""Curated connectors, each checked against its vendor's own documentation.

Every remote URL below is the one the vendor documents (``docs_url``) for its own
server, on the date in ``checked``; a vendor with no server of its own is left out
rather than pointed at someone else's (docs/connectors.md lists them). ``auth`` says
how MIZAN signs in: ``oauth`` (a browser window), ``headers`` (the person pastes a
token into ``header_name``) or ``none``. For ``oauth``, ``registration`` says how
MIZAN becomes a client of the vendor: ``dcr`` (it registers itself, RFC 7591),
``cimd`` (its client metadata document, which needs MIZAN on an https address) or
``client`` (the vendor registers no outside client by itself: the person creates
one as ``client_setup`` says and enters its ID and secret; ``scopes`` are the ones
the vendor documents). Registration was read from each vendor's
``/.well-known/oauth-authorization-server`` as well as its docs. Local presets run
as stdio servers, in the person's sandbox unless an administrator may run them on
the host.
"""

from __future__ import annotations

import copy

_GOOGLE = "https://www.googleapis.com/auth/"
_GOOGLE_SETUP = (
    "Google registers no outside client by itself. In a Google Cloud project, enable "
    "the {api} API and its MCP API, create an OAuth client of type Web application, "
    "choose Use this client for an AI-powered agent, add this MIZAN's sign-in return "
    "address as a redirect URI, then enter the client ID and secret here."
)

PRESETS: list[dict] = [
    {
        "id": "github",
        "name": "GitHub",
        "description": "Repositories, issues, pull requests and Actions. Uses a personal access "
        "token; GitHub's own sign-in needs an OAuth app registered for MIZAN (client ID).",
        "transport": "http",
        "url": "https://api.githubcopilot.com/mcp/",
        "auth": "headers",
        "header_name": "Authorization",
        "header_hint": "Bearer <GitHub personal access token>",
        "docs_url": "https://docs.github.com/en/copilot/how-tos/provide-context/use-mcp/set-up-the-github-mcp-server",
        "checked": "2026-11-28",
        "official": True,
    },
    {
        "id": "notion",
        "name": "Notion",
        "description": "Search, read and edit pages and databases in your Notion workspace.",
        "transport": "http",
        "url": "https://mcp.notion.com/mcp",
        "auth": "oauth",
        "docs_url": "https://developers.notion.com/guides/mcp/get-started-with-mcp",
        "registration": "dcr",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "linear",
        "name": "Linear",
        "description": "Find, create and update Linear issues, projects and comments.",
        "transport": "http",
        "url": "https://mcp.linear.app/mcp",
        "auth": "oauth",
        "docs_url": "https://linear.app/docs/mcp",
        "registration": "dcr",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "atlassian",
        "name": "Atlassian (Jira, Confluence)",
        "description": "Jira issues and Confluence pages through Atlassian's Rovo MCP server.",
        "transport": "http",
        "url": "https://mcp.atlassian.com/v2/mcp",
        "auth": "oauth",
        "docs_url": "https://support.atlassian.com/atlassian-rovo-mcp-server/docs/getting-started-with-the-atlassian-remote-mcp-server/",
        "registration": "dcr",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "sentry",
        "name": "Sentry",
        "description": "Errors, issues and releases from your Sentry organisation.",
        "transport": "http",
        "url": "https://mcp.sentry.dev/mcp",
        "auth": "oauth",
        "docs_url": "https://mcp.sentry.dev/",
        "registration": "dcr",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "stripe",
        "name": "Stripe",
        "description": "Customers, payments, invoices and the Stripe docs. Signs in with OAuth; "
        "an agent API key in the Authorization header also works.",
        "transport": "http",
        "url": "https://mcp.stripe.com",
        "auth": "oauth",
        "docs_url": "https://docs.stripe.com/mcp",
        "registration": "dcr",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "huggingface",
        "name": "Hugging Face",
        "description": "Search models, datasets, Spaces and papers on the Hugging Face Hub.",
        "transport": "http",
        "url": "https://huggingface.co/mcp",
        "auth": "headers",
        "header_name": "Authorization",
        "header_hint": "Bearer <Hugging Face access token>",
        "docs_url": "https://huggingface.co/docs/hub/hf-mcp-server",
        "checked": "2026-11-28",
        "official": True,
    },
    {
        "id": "cloudflare-docs",
        "name": "Cloudflare documentation",
        "description": "Search Cloudflare's developer documentation. No sign-in.",
        "transport": "http",
        "url": "https://docs.mcp.cloudflare.com/mcp",
        "auth": "none",
        "docs_url": "https://developers.cloudflare.com/agents/model-context-protocol/mcp-servers-for-cloudflare/",
        "checked": "2026-11-28",
        "official": True,
    },
    {
        "id": "vercel",
        "name": "Vercel",
        "description": "Projects, deployments, logs and the Vercel docs. Vercel accepts clients "
        "that publish a client metadata document, which needs MIZAN on an https address "
        "(MIZAN_PUBLIC_URL).",
        "transport": "http",
        "url": "https://mcp.vercel.com",
        "auth": "oauth",
        "docs_url": "https://vercel.com/docs/agent-resources/vercel-mcp",
        "registration": "cimd",
        "checked": "2026-11-28",
        "official": True,
    },
    {
        "id": "gmail",
        "name": "Gmail",
        "description": "Search and read your mail, and write drafts and labels in Gmail.",
        "transport": "http",
        "url": "https://gmailmcp.googleapis.com/mcp/v1",
        "auth": "oauth",
        "registration": "client",
        "scopes": [_GOOGLE + "gmail.readonly", _GOOGLE + "gmail.compose", _GOOGLE + "gmail.modify"],
        "client_setup": _GOOGLE_SETUP.format(api="Gmail"),
        "docs_url": "https://developers.google.com/workspace/guides/configure-mcp-servers",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "google-calendar",
        "name": "Google Calendar",
        "description": "See your calendars and free time, and add or change events.",
        "transport": "http",
        "url": "https://calendarmcp.googleapis.com/mcp/v1",
        "auth": "oauth",
        "registration": "client",
        "scopes": [
            _GOOGLE + "calendar.calendarlist.readonly",
            _GOOGLE + "calendar.events.freebusy",
            _GOOGLE + "calendar.events.readonly",
            _GOOGLE + "calendar.events",
        ],
        "client_setup": _GOOGLE_SETUP.format(api="Google Calendar"),
        "docs_url": "https://developers.google.com/workspace/guides/configure-mcp-servers",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "google-drive",
        "name": "Google Drive",
        "description": "Search and read your Drive files, and create files MIZAN made.",
        "transport": "http",
        "url": "https://drivemcp.googleapis.com/mcp/v1",
        "auth": "oauth",
        "registration": "client",
        "scopes": [_GOOGLE + "drive.readonly", _GOOGLE + "drive.file"],
        "client_setup": _GOOGLE_SETUP.format(api="Google Drive"),
        "docs_url": "https://developers.google.com/workspace/guides/configure-mcp-servers",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "slack",
        "name": "Slack",
        "description": "Search public channels, read their threads and send messages as you.",
        "transport": "http",
        "url": "https://mcp.slack.com/mcp",
        "auth": "oauth",
        "registration": "client",
        # user-token scopes; Slack lists the scope each of its tools needs
        "scopes": ["search:read.public", "channels:history", "chat:write", "users:read"],
        "client_setup": "Slack registers no outside client by itself, and only internal "
        "or Marketplace apps may use its MCP server. Create an internal Slack app with "
        "these user scopes, add this MIZAN's sign-in return address as a redirect URL, "
        "have a workspace admin approve it, then enter its client ID and secret here.",
        "docs_url": "https://docs.slack.dev/ai/slack-mcp-server",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "asana",
        "name": "Asana",
        "description": "Find, create and update tasks, projects and comments in Asana.",
        "transport": "http",
        "url": "https://mcp.asana.com/v2/mcp",
        "auth": "oauth",
        "registration": "client",
        "client_setup": "Asana's V2 server registers no outside client by itself. In "
        "Asana's developer console create an MCP app, add this MIZAN's sign-in return "
        "address as its redirect URL, then enter its client ID and secret here.",
        "docs_url": "https://developers.asana.com/docs/connecting-mcp-clients-to-asanas-v2-server",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "zapier",
        "name": "Zapier",
        "description": "Run the actions you chose in Zapier across thousands of apps.",
        "transport": "http",
        "url": "https://mcp.zapier.com/api/v1/connect",
        "auth": "oauth",
        "registration": "dcr",
        "docs_url": "https://docs.zapier.com/mcp",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "canva",
        "name": "Canva",
        "description": "Search, create and edit your Canva designs and export them.",
        "transport": "http",
        "url": "https://api.canva.com/connect/v1/mcp",
        "auth": "oauth",
        "registration": "client",
        "client_setup": "Canva registers no outside client by itself. In the Canva "
        "Developer Portal create an integration with Canva MCP turned on, add this "
        "MIZAN's sign-in return address as a redirect URL, then enter its client ID and "
        "secret here.",
        "docs_url": "https://www.canva.dev/blog/developers/canva-mcp-ga/",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "hubspot",
        "name": "HubSpot",
        "description": "Read and update contacts, companies, deals and tickets in your CRM.",
        "transport": "http",
        "url": "https://mcp.hubspot.com",
        "auth": "oauth",
        "registration": "client",
        "client_setup": "HubSpot registers no outside client by itself. In your HubSpot "
        "developer account create a custom MCP connector, add this MIZAN's sign-in return "
        "address as its redirect URL, then enter its client ID and secret here.",
        "docs_url": "https://developers.hubspot.com/docs/apps/developer-platform/build-apps/integrate-with-the-remote-hubspot-mcp-server",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "box",
        "name": "Box",
        "description": "Search, read and ask questions of the files in your Box.",
        "transport": "http",
        "url": "https://mcp.box.com",
        "auth": "oauth",
        "registration": "client",
        "scopes": ["root_readwrite", "ai.readwrite"],
        "client_setup": "Box registers no outside client by itself. A Box administrator "
        "turns on the Box MCP server integration in the Admin Console, adds this MIZAN's "
        "sign-in return address as a redirect URI, and gives you its client ID and "
        "secret to enter here.",
        "docs_url": "https://developer.box.com/guides/box-mcp/remote/",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "dropbox",
        "name": "Dropbox",
        "description": "Search, read and save files and shared links in your Dropbox.",
        "transport": "http",
        "url": "https://mcp.dropbox.com/mcp",
        "auth": "oauth",
        "registration": "client",
        "scopes": [
            "account_info.read",
            "files.metadata.read",
            "files.content.read",
            "files.content.write",
            "sharing.read",
            "sharing.write",
            "file_requests.read",
            "file_requests.write",
        ],
        "client_setup": "Dropbox registers only the clients it names by itself. Create "
        "a Dropbox app with these permissions, add this MIZAN's sign-in return address "
        "as a redirect URI, then enter its app key and app secret here.",
        "docs_url": "https://help.dropbox.com/integrations/connect-dropbox-mcp-server",
        "checked": "2026-12-11",
        "official": True,
    },
    {
        "id": "filesystem",
        "name": "Files (sandbox)",
        "description": "Read and write files under /workspace in your own sandbox.",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-filesystem", "/workspace"],
        "auth": "none",
        "docs_url": "https://github.com/modelcontextprotocol/servers/tree/main/src/filesystem",
        "checked": "2026-11-28",
        "official": True,
    },
    {
        "id": "fetch",
        "name": "Fetch web pages",
        "description": "Fetch a web page and read it as Markdown (through the sandbox's network).",
        "transport": "stdio",
        "command": "uvx",
        "args": ["mcp-server-fetch"],
        "auth": "none",
        "docs_url": "https://pypi.org/project/mcp-server-fetch/",
        "checked": "2026-11-28",
        "official": True,
    },
    {
        # The sandbox image carries ForgeKit (docker/Dockerfile.workspace-runtime), so the
        # server starts without a download; it works on /workspace of its own sandbox.
        "id": "forge-cortex",
        "name": "ForgeKit cortex (sandbox)",
        "description": "ForgeKit's cortex tools (impact prediction, substrate and assumption "
        "checks, evidence, memory and its ledger) over /workspace in your own sandbox.",
        "transport": "stdio",
        "command": "forge",
        "args": ["cortex-mcp"],
        "auth": "none",
        "docs_url": "https://github.com/CodeWithJuber/forgekit/blob/main/docs/INTEGRATIONS.md",
        "checked": "2026-11-28",
        "official": True,
    },
]


def presets() -> list[dict]:
    return copy.deepcopy(PRESETS)
