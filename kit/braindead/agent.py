"""Official Harbor entry point: braindead.agent:BrainDead."""
import os
import httpx
from openai import AsyncOpenAI
from harbor.agents.base import BaseAgent, AgentCapabilities
from harbor.agents.terminus_2.terminus_2 import Terminus2
from .engine import Engine
from . import __version__


class BrainDead(BaseAgent):
    general_only=False
    MODEL_CONNECTION=Terminus2.MODEL_CONNECTION
    capabilities=AgentCapabilities(base_url=True,atif=True)

    @staticmethod
    def name():
        return "braindead"

    def version(self):
        return __version__

    async def setup(self,environment):
        pass

    async def run(self,instruction,environment,context):
        conn=self.model_connection
        models=[s.strip() for s in os.environ["VNPTAI_MODELS"].split(",") if s.strip()]
        async with AsyncOpenAI(base_url=conn.resolved_base_url,api_key=conn.api_key,
            timeout=85,max_retries=0,http_client=httpx.AsyncClient(follow_redirects=False)) as client:
            await Engine(client=client,models=models,environment=environment,instruction=instruction,
                         logs=self.logs_dir,context=context,session=self.session_id,
                         secret=conn.api_key,general_only=self.general_only).run()


class GeneralBrainDead(BrainDead):
    """Ablation entry point for isolated trials. Does not change the official runner."""
    general_only=True
