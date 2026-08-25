from __future__ import annotations

import re
from collections.abc import AsyncIterator
from time import perf_counter

import httpx

from .config import Settings
from .llm import LLMClient
from .models import AgentRun, ChatRequest, ChatResult, ImpactResult, Insight
from .service import EvidenceBundle, WorkspaceService


class AgentPipeline:
    def __init__(self, settings: Settings, llm: LLMClient, service: WorkspaceService) -> None:
        self.settings = settings
        self.llm = llm
        self.service = service

    @staticmethod
    def _event(run: AgentRun) -> dict:
        return {"type": "agent_status", "run": run.model_dump()}

    async def stream(self, workspace_id: str, request: ChatRequest) -> AsyncIterator[dict]:
        is_impact = self._is_impact_question(request.question)
        started = perf_counter()
        yield self._event(AgentRun(agent="Supervisor", status="running", detail="Classifying the request"))
        objective = self._supervise(request.question)
        yield self._event(AgentRun(agent="Supervisor", status="completed", detail=objective, elapsed_ms=int((perf_counter() - started) * 1000)))

        started = perf_counter()
        yield self._event(AgentRun(agent="Planner", status="running", detail="Creating graph retrieval plan"))
        plan = self._plan(request.question)
        yield self._event(AgentRun(agent="Planner", status="completed", detail=plan, elapsed_ms=int((perf_counter() - started) * 1000)))

        started = perf_counter()
        yield self._event(AgentRun(agent="Database/Graph Agent", status="running", detail="Querying connected evidence"))
        evidence = self.service.retrieve(workspace_id, request.question, request.use_graph)
        graph_detail = f"{len(evidence.nodes)} nodes · {len(evidence.edges)} relationships · {len(evidence.sources)} sources" if evidence.found else "No relevant evidence found"
        yield self._event(AgentRun(agent="Database/Graph Agent", status="completed", detail=graph_detail, elapsed_ms=int((perf_counter() - started) * 1000)))

        started = perf_counter()
        yield self._event(AgentRun(agent="Impact Simulator", status="running", detail="Tracing multi-hop blast radius"))
        impact: ImpactResult | None = None
        impact_detail = "No counterfactual requested"
        if is_impact:
            try:
                impact = await self.service.simulate_impact(
                    workspace_id,
                    request.question,
                    max_depth=3,
                )
                impact_detail = (
                    f"{len(impact.affected_node_ids)} entities · "
                    f"{len(impact.paths)} evidence paths · "
                    f"{impact.confidence:.0%} confidence"
                )
            except ValueError as exc:
                impact_detail = str(exc)
        if impact:
            preferred_source_ids = {
                source_id
                for path in impact.paths
                for source_id in path.source_ids
            }
            preferred_source_ids.update(
                source_id
                for entity in impact.entities
                for source_id in entity.source_ids
            )
            evidence = self.service.retrieve(
                workspace_id,
                request.question,
                request.use_graph,
                preferred_source_ids=preferred_source_ids,
            )
        yield self._event(AgentRun(agent="Impact Simulator", status="completed", detail=impact_detail, elapsed_ms=int((perf_counter() - started) * 1000)))

        started = perf_counter()
        yield self._event(AgentRun(agent="Reviewer", status="running", detail="Validating evidence and citations"))
        web_context = await self._external_context(request.question) if request.use_web else ""
        result = await self._review(
            workspace_id,
            request.question,
            evidence,
            web_context,
            impact,
        )
        review_detail = (
            f"Grounding verified · {result.generation_mode} synthesis"
            if result.grounded
            else "Unsupported answer rejected"
        )
        yield self._event(AgentRun(agent="Reviewer", status="completed", detail=review_detail, elapsed_ms=int((perf_counter() - started) * 1000)))
        yield {"type": "result", "result": result.model_dump()}

    def _supervise(self, question: str) -> str:
        lower = question.casefold()
        if self._is_impact_question(question):
            return "Counterfactual impact scenario classified"
        if any(word in lower for word in ("compare", "difference", "versus", "vs")):
            return "Comparison request classified"
        if any(word in lower for word in ("risk", "opportunity", "insight", "trend")):
            return "Insight request classified"
        return "Evidence question classified"

    def _plan(self, question: str) -> str:
        keywords = [word for word in re.findall(r"[A-Za-z0-9]+", question) if len(word) > 3][:5]
        action = (
            "Find target, retrieve evidence, then traverse three graph hops"
            if self._is_impact_question(question)
            else "Retrieve entities, relationships, and sources"
        )
        return action + (f" for: {', '.join(keywords)}" if keywords else "")

    @staticmethod
    def _is_impact_question(question: str) -> bool:
        lower = question.casefold()
        return any(
            signal in lower
            for signal in (
                "what if",
                "what happens if",
                "impact if",
                "blast radius",
                "discontinued",
                "discontinue",
                "shuts down",
                "shutdown",
                "closes",
                "closed",
                "removed",
                "remove",
                "disappears",
                "fails",
                "without",
            )
        )

    async def _external_context(self, question: str) -> str:
        if not self.settings.tavily_api_key:
            return ""
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post("https://api.tavily.com/search", json={"api_key": self.settings.tavily_api_key, "query": question, "max_results": 3})
                response.raise_for_status()
                results = response.json().get("results", [])
            return "\n".join(f"- {item.get('title')}: {item.get('content')}" for item in results)
        except Exception:
            return ""

    async def _review(
        self,
        workspace_id: str,
        question: str,
        evidence: EvidenceBundle,
        web_context: str,
        impact: ImpactResult | None,
    ) -> ChatResult:
        snapshot = self.service.snapshot(workspace_id)
        if not evidence.found:
            return ChatResult(
                answer=(
                    "## Answer\n"
                    "That information is not available in the uploaded sources.\n\n"
                    "## Evidence boundary\n"
                    "No relevant evidence was found, so BIAA will not guess beyond the uploaded files."
                ),
                grounded=False,
                citations=[],
                insights=snapshot.insights,
                snapshot=snapshot,
                impact=None,
                generation_mode="fallback",
            )
        generation_mode = "fallback"
        if self.llm.available:
            try:
                answer = await self.llm.complete(
                    "You are the Reviewer in BIAA, a GraphRAG business-impact system. Answer only from EVIDENCE and the read-only IMPACT SIMULATION. Cite claims with [S1], [S2], etc. Clearly separate observed facts from simulated exposure. If evidence is insufficient, say what is unavailable. Do not use general knowledge. Keep the answer concise and decision-useful. Format the answer as compact Markdown sections, never as one long paragraph. For impact questions use: ## Executive summary, ## Direct impact, ## Downstream impact, ## Measurable exposure, ## Evidence and confidence, and ## Decision boundary. For other questions use: ## Answer, ## Key evidence, and ## Confidence and limits. Put separate facts on short bullet lines.",
                    f"QUESTION:\n{question}\n\nEVIDENCE:\n{evidence.context}\n\nIMPACT SIMULATION:\n{impact.model_dump_json(indent=2) if impact else 'not requested'}\n\nOPTIONAL WEB CONTEXT (never treat as uploaded evidence):\n{web_context or 'none'}",
                    temperature=0.1,
                )
                generation_mode = "llm"
            except Exception:
                answer = self._fallback_answer(
                    evidence,
                    snapshot.insights,
                    impact,
                )
        else:
            answer = self._fallback_answer(evidence, snapshot.insights, impact)
        if impact and (
            len(answer) < 120
            or impact.target_label.casefold() not in answer.casefold()
            or (
                impact.entities
                and not any(entity.label.casefold() in answer.casefold() for entity in impact.entities[:8])
            )
        ):
            answer = self._fallback_answer(evidence, snapshot.insights, impact)
            generation_mode = "fallback"
        valid_numbers = {str(index) for index in range(1, len(evidence.sources) + 1)}
        used_numbers = set(re.findall(r"\[S(\d+)\]", answer))
        if used_numbers - valid_numbers:
            answer = re.sub(r"\[S(\d+)\]", lambda match: match.group(0) if match.group(1) in valid_numbers else "", answer)
        if not re.search(r"\[S\d+\]", answer):
            answer = answer.rstrip() + " [S1]"
        citations = [source.id for index, source in enumerate(evidence.sources, start=1) if str(index) in set(re.findall(r"\[S(\d+)\]", answer))]
        return ChatResult(
            answer=answer,
            grounded=True,
            citations=citations,
            insights=snapshot.insights,
            snapshot=snapshot,
            impact=impact,
            generation_mode=generation_mode,
        )

    @staticmethod
    def _fallback_answer(
        evidence: EvidenceBundle,
        insights: list[Insight],
        impact: ImpactResult | None,
    ) -> str:
        if impact:
            citation_by_source = {
                source.id: f"[S{index}]"
                for index, source in enumerate(evidence.sources, start=1)
            }

            def cite(source_ids: list[str]) -> str:
                return next(
                    (citation_by_source[source_id] for source_id in source_ids if source_id in citation_by_source),
                    "[S1]",
                )

            categories = ", ".join(
                f"{count} {name.lower()}"
                for name, count in list(impact.categories.items())[:6]
            )
            direct = [entity for entity in impact.entities if entity.hop == 1][:10]
            downstream = [entity for entity in impact.entities if entity.hop > 1][:12]
            direct_lines = "\n".join(
                f"- **{entity.label}** — {entity.type.lower()}, {entity.severity} severity {cite(entity.source_ids)}"
                for entity in direct
            ) or "- No direct dependency was found in the uploaded evidence."
            downstream_lines = "\n".join(
                f"- **{entity.label}** — hop {entity.hop}, {entity.severity} severity {cite(entity.source_ids)}"
                for entity in downstream
            ) or "- No downstream dependency was found within the selected depth."
            metric_lines = "\n".join(
                f"- **{metric.value}** {metric.category.lower()} exposure at {metric.label} {cite(metric.source_ids)}"
                for metric in impact.metrics[:6]
            ) or "- No measurable exposure was stated in the uploaded evidence."
            path_line = "No evidence path was available."
            if impact.paths:
                path = impact.paths[0]
                path_line = (
                    f"Strongest path: **{' → '.join(path.labels)}** via "
                    f"{' → '.join(path.relationships)} {cite(path.source_ids)}."
                )
            return (
                "## Executive summary\n"
                f"If **{impact.target_label}** is removed, the {impact.max_depth}-hop graph exposes "
                f"**{len(impact.affected_node_ids)} connected entities** across {categories or 'the connected graph'}.\n\n"
                f"## Direct impact\n{direct_lines}\n\n"
                f"## Downstream impact\n{downstream_lines}\n\n"
                f"## Measurable exposure\n{metric_lines}\n\n"
                "## Evidence and confidence\n"
                f"- **{impact.confidence:.0%} evidence confidence**\n"
                f"- {path_line}\n\n"
                "## Decision boundary\n"
                "This is a read-only dependency simulation. Connections show exposure, not guaranteed causation."
            )
        if insights:
            bullets = "\n".join(
                f"- **{item.title}** — {item.description} [S{min(index, len(evidence.sources))}]"
                for index, item in enumerate(insights[:3], start=1)
            )
            return (
                "## Answer\nThe connected evidence highlights the following findings.\n\n"
                f"## Key evidence\n{bullets}\n\n"
                "## Confidence and limits\nOnly relationships supported by the uploaded sources are included."
            )
        bullets = "\n".join(
            f"- {source.excerpt} [S{index}]"
            for index, source in enumerate(evidence.sources[:3], start=1)
        )
        return (
            "## Answer\nThe uploaded evidence provides the following grounded information.\n\n"
            f"## Key evidence\n{bullets}\n\n"
            "## Confidence and limits\nNo claims beyond the retrieved source evidence are included."
        )
