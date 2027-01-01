"""API v1 router."""

from fastapi import APIRouter

from omnexa.api.v1.routes import (
    admin,
    agents,
    ai_gateway,
    audits,
    auth,
    billing,
    browser,
    client_brain,
    competitors,
    content,
    converged,
    conversations,
    files,
    finetuning,
    health,
    integrations,
    jobs,
    mail,
    markets,
    memory,
    metrics,
    models,
    opportunities,
    organizations,
    providers,
    rag,
    routing,
    sandbox,
    search,
    self_healing,
    seo,
    tools,
    trends,
    workflows,
)

api_router = APIRouter()

api_router.include_router(auth.router, prefix="/auth", tags=["Auth"])
api_router.include_router(organizations.router, prefix="/organizations", tags=["Organizations"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["Jobs"])
api_router.include_router(conversations.projects_router, prefix="/projects", tags=["Projects"])
api_router.include_router(
    conversations.conversations_router, prefix="/conversations", tags=["Conversations"]
)
api_router.include_router(conversations.messages_router, prefix="/messages", tags=["Messages"])
api_router.include_router(ai_gateway.router, prefix="/gateway", tags=["AI Gateway"])
api_router.include_router(providers.router, prefix="/providers", tags=["Providers"])
api_router.include_router(models.router, prefix="/models", tags=["Models"])
api_router.include_router(tools.router, prefix="/tools", tags=["Tools"])
api_router.include_router(sandbox.router, prefix="/sandbox", tags=["Sandbox"])
api_router.include_router(browser.router, prefix="/browser", tags=["Browser"])
api_router.include_router(finetuning.router, prefix="/finetuning", tags=["Fine-tuning"])
api_router.include_router(files.router, prefix="/files", tags=["Files"])
api_router.include_router(rag.router, prefix="/rag", tags=["RAG"])
api_router.include_router(agents.router, prefix="/agents", tags=["Agents"])
api_router.include_router(integrations.router, tags=["Integrations"])
api_router.include_router(integrations.webhook_router, tags=["Webhooks"])
api_router.include_router(seo.router)
api_router.include_router(competitors.router)
api_router.include_router(markets.router)
api_router.include_router(trends.router)
api_router.include_router(opportunities.router)
api_router.include_router(content.router)
api_router.include_router(routing.router)
api_router.include_router(memory.router, prefix="/memory", tags=["Memory"])
api_router.include_router(search.router, prefix="/search", tags=["Search"])
api_router.include_router(audits.router, prefix="/audits", tags=["Audits"])
api_router.include_router(client_brain.router, prefix="/client-brain", tags=["Client Brain"])
api_router.include_router(billing.router, prefix="/billing", tags=["Billing"])
api_router.include_router(mail.router, prefix="/mail", tags=["Mail"])
api_router.include_router(self_healing.router, prefix="/self-healing", tags=["Self-Healing"])
api_router.include_router(metrics.router, prefix="/metrics", tags=["Performance"])
api_router.include_router(admin.router)
api_router.include_router(converged.router)


api_router.include_router(workflows.router)
api_router.include_router(health.router)
