"""MCP Server — 将ToolRegistry暴露为MCP协议"""
import json
from .tools.registry import ToolRegistry


class MCPServer:
    """MCP协议Server

    将ToolRegistry暴露为MCP标准的JSON-RPC接口。
    文档: https://modelcontextprotocol.io/
    """

    def __init__(self, registry: ToolRegistry):
        self.registry = registry

    def handle_request(self, request: dict) -> dict:
        """处理MCP请求"""
        method = request.get("method", "")
        params = request.get("params", {})
        req_id = request.get("id", 0)

        handlers = {
            "tools/list": self._list_tools,
            "tools/call": self._call_tool,
            "resources/list": self._list_resources,
            "resources/read": self._read_resource,
        }

        handler = handlers.get(method)
        if handler:
            try:
                result = handler(params)
                return {"jsonrpc": "2.0", "id": req_id, "result": result}
            except Exception as e:
                return {"jsonrpc": "2.0", "id": req_id,
                        "error": {"code": -32000, "message": str(e)}}

        return {"jsonrpc": "2.0", "id": req_id,
                "error": {"code": -32601, "message": f"未知方法: {method}"}}

    def _list_tools(self, params: dict) -> dict:
        """列出所有可用工具"""
        tools = []
        for name, tool in self.registry._tools.items():
            tools.append({
                "name": name,
                "description": tool.description,
                "inputSchema": tool.schema["function"]["parameters"],
            })
        return {"tools": tools}

    def _call_tool(self, params: dict) -> dict:
        """调用工具"""
        name = params.get("name", "")
        arguments = params.get("arguments", {})

        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {}

        result = self.registry.execute(name, arguments)
        return {
            "content": [{"type": "text", "text": str(result)}],
            "isError": result.startswith("Error:"),
        }

    def _list_resources(self, params: dict) -> dict:
        """列出可用资源"""
        return {"resources": [
            {"uri": "spec://current", "name": "当前项目Spec",
             "description": "当前项目的需求规格"},
            {"uri": "files://generated", "name": "已生成文件列表",
             "description": "所有已生成的代码文件"},
        ]}

    def _read_resource(self, params: dict) -> dict:
        """读取资源"""
        uri = params.get("uri", "")
        if uri == "spec://current":
            spec_tool = self.registry._tools.get("get_spec")
            if spec_tool:
                content = spec_tool.execute({})
                return {"contents": [{"uri": uri, "text": content}]}
        return {"contents": [{"uri": uri, "text": "资源不可用"}]}

    def serve_stdio(self):
        """通过stdio运行MCP Server"""
        import sys
        print("MCP Server started (stdio mode)", file=sys.stderr)
        for line in sys.stdin:
            try:
                request = json.loads(line.strip())
                response = self.handle_request(request)
                print(json.dumps(response), flush=True)
            except json.JSONDecodeError:
                continue
            except Exception as e:
                error_resp = {"jsonrpc": "2.0", "id": None,
                              "error": {"code": -32700, "message": str(e)}}
                print(json.dumps(error_resp), flush=True)
