"""Measure GUI target selection from a self-created screenshot, not a real task."""
import asyncio, json, sys
from pathlib import Path
from smoke import Synthetic
from connect import get_key, URL, MODELS
from braindead.actions import Container
from braindead.special import schemas
import httpx
from openai import AsyncOpenAI

async def main():
    key=get_key(Path(sys.argv[1]))
    env=Container(None,'DISPLAY=:99')
    tool=next(t for t in schemas(env.task) if t["function"]["name"]=="gui")
    with Synthetic() as s:
        env.env=s
        r=await s.exec("""convert -size 1280x800 xc:'#f4f8fa' -fill '#1a2c40' -font DejaVu-Sans -pointsize 22 -draw "text 53,52 'Records' text 50,197 'Order 4738' text 50,321 'Order 7391' text 50,445 'Order 2117'" -fill '#085c95' -draw 'roundrectangle 787,164 961,214 5,5 roundrectangle 787,288 961,338 5,5 roundrectangle 787,412 961,462 5,5' -fill white -draw "text 839,197 'Open' text 839,321 'Open' text 839,445 'Open'" /tmp/t2-view-mock.png""",15)
        assert r.return_code==0
        image=await env.view_image('/tmp/t2-view-mock.png')
        assert isinstance(image,list)
    async with AsyncOpenAI(api_key=key,base_url=URL,max_retries=0,http_client=httpx.AsyncClient(follow_redirects=False), timeout=35) as client:
        for mode in ("tool","user"):
            for model in MODELS:
                msgs=[dict(role="system",content="Bạn thao tác trên màn hình 1280x800. Lưới chia ô 100px. Click vào tâm nút đúng dòng."),
                      dict(role="user",content="Mở nút Open của Order 7391. Chỉ click 1 lần.")]
                if mode=="tool":
                    msgs+=[dict(role="assistant",content="",tool_calls=[dict(type="function",id="screen01",function=dict(name="gui",arguments='{"operation":"screenshot"}'))]),
                           dict(role="tool",content=image,tool_call_id="screen01")]
                else:
                    msgs[-1]["content"]=[dict(type="text",text=msgs[-1]["content"]),*image]
                try:
                    reply=await client.chat.completions.create(model=model,messages=msgs,tools=[tool],tool_choice="required",
                                                               temperature=.15,max_tokens=180,parallel_tool_calls=False,stream=False)
                    args=json.loads(reply.choices[0].message.tool_calls[0].function.arguments)
                    x,y=int(args.get('x',-1)),int(args.get('y',-1))
                    assert type(x)==type(y)==int
                    print(model.split("/")[-1],mode,x,y,"hit" if 787<=x<=961 and 288<=y<=338 else "miss",reply.usage.total_tokens,flush=True)
                except Exception as e:
                    print(model.split("/")[-1], mode,type(e).__name__,getattr(e,"status_code",None),flush=True)
                await asyncio.sleep(7)


if __name__=="__main__":
    asyncio.run(main())
