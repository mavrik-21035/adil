import httpx
from typing import Dict, Any, Optional
from backend.app.config import settings

class LLMFallbackEngine:
    def __init__(self):
        self.base_url = settings.OLLAMA_BASE_URL.rstrip("/")
        self.model = settings.OLLAMA_MODEL
        self.enabled = settings.OLLAMA_ENABLED

    async def _call_ollama(self, prompt: str, *, system_prompt: str) -> str:
        if not self.enabled:
            raise RuntimeError("Ollama is disabled in settings.")

        payload = {
            "model": self.model,
            "stream": False,
            "keep_alive": "15m",
            "options": {"num_predict": 128},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(f"{self.base_url}/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()
            message = data.get("message", {})
            content = message.get("content", "").strip()
            if not content:
                raise ValueError("Empty response from Ollama.")
            return content

    async def fallback_interpret(self, query: str, context: Optional[str] = None) -> Dict[str, Any]:
        """
        Local Ollama fallback for interpreting unclear queries.
        If Ollama is unavailable, return a rule-based fallback response gracefully.
        """
        if not self.enabled:
            return {
                "interpretation": f"Low confidence query interpreted using default oceanography rule heuristics: '{query}'",
                "confidence_boost": 0.15,
                "llm_used": False,
            }

        try:
            system_prompt = (
                "You are OceanIQ, an ARGO ocean data specialist. "
                "Interpret the user's query and summarize which ocean parameters or regions should be inspected. "
                "Keep the answer to 2 sentences."
            )
            prompt = (
                f"User query: '{query}'. "
                f"Context: {context if context else 'No additional telemetry context provided.'}"
            )
            response_text = await self._call_ollama(prompt, system_prompt=system_prompt)
            return {
                "interpretation": response_text,
                "confidence_boost": 0.30,
                "llm_used": True,
            }
        except Exception as e:
            return {
                "interpretation": f"Fallback error: {str(e)}. Defaulting to rule-based retrieval.",
                "confidence_boost": 0.0,
                "llm_used": False,
            }

    async def chat(self, query: str, context: Optional[str] = None) -> str:
        """
        Direct conversational chat endpoint using the local Ollama model.
        """
        if not self.enabled:
            return "Local AI is disabled."

        try:
            system_instruction = (
                "You are OceanIQ, a helpful oceanography and ARGO-data assistant. "
                "Answer only what the user asked, in one concise sentence for simple questions. "
                "Do not add an introduction, background, unrelated facts, suggestions, or a follow-up. "
                "Use the supplied OceanIQ telemetry as the only source for claims about retrieved measurements. "
                "Never invent measurements, averages, coverage, or comparisons. "
                "If data is missing, say so briefly. For a comparison, mention every requested region and no unsupported values."
            )

            prompt = (
                f"User question:\n{query}\n\n"
                f"OceanIQ telemetry context:\n{context if context else 'No telemetry context was retrieved.'}"
            )
            return await self._call_ollama(prompt, system_prompt=system_instruction)
        except Exception as e:
            return f"Local AI is unavailable: {e}"

llm_fallback = LLMFallbackEngine()

