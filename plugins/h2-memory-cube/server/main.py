"""Stdio MCP adapter. JSON Lines only on stdout. No network calls."""
import sys
import json
from cube import run, schema, encode, descriptions

def answer(msg):
    mid=msg.get('id')
    def fail(code,message):
        return dict(jsonrpc='2.0',id=mid,error=dict(code=code,message=message))
    method=msg.get('method')
    if 'id' not in msg:
        return None
    params=msg.get('params') or {}
    if not isinstance(params,dict):
        return fail(-32602,'Invalid params')
    if method=='initialize':
        ver=params.get('protocolVersion')
        result=dict(protocolVersion=ver if ver in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25') else '2025-11-25',
                    capabilities={'tools':{}},serverInfo=dict(name='h2-memory-cube',version='0.2.0'))
    elif method=='ping':
        result={}
    elif method=='tools/list':
        result=dict(tools=[dict(name=n,description=descriptions[n],inputSchema=s,
                 annotations=dict(readOnlyHint=n!='h2_index',destructiveHint=n=='h2_index',
                                  openWorldHint=False)) for n,s in schema.items()])
    elif method=='tools/call':
        name=params.get('name')
        if not isinstance(name,str) or name not in schema:
            return fail(-32602,'Unknown tool')
        try:
            data=run(name,params.get('arguments',{}))
            result=dict(content=[dict(type='text',text=encode(data))],isError=False)
        except (OSError,KeyError,TypeError,IndexError,ValueError,RecursionError) as exc:
            message=str(exc) if type(exc)==ValueError else '本机读写或数据校验失败，已停止。请检查权限和原始记录。'
            result=dict(content=[dict(type='text',text=message)],isError=True)
    else:
        return fail(-32601,'Method not found')
    return dict(jsonrpc='2.0',id=mid,result=result)

if __name__=='__main__':
    for line in sys.stdin.buffer:
        try:
            msg=json.loads(line)
            if not isinstance(msg,dict):
                raise ValueError()
            response=answer(msg)
        except (ValueError,RecursionError):
            response=dict(jsonrpc='2.0',id=None,error=dict(code=-32700,message='Parse error'))
        if response is not None:
            print(encode(response),flush=True)
