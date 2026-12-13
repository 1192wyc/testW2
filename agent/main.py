import os
import subprocess
from pathlib import Path
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, MessagesState
from langchain_core.tools import tool

load_dotenv()
PROJECT_ROOT = Path(os.environ["PROJECT_ROOT"]).resolve()

llm = ChatOpenAI(
    base_url=os.environ["BASE_URL"],
    api_key=os.environ["API_KEY"],
    model=os.environ["MODEL_NAME"]
)

# -------- 工具定义，就是 Agent 能调用的动作 --------
@tool
def read_file(file_name: str) -> str:
    """读取项目内的文件，只允许 PROJECT_ROOT 下的文件"""
    fp = (PROJECT_ROOT / file_name).resolve()
    if not fp.is_relative_to(PROJECT_ROOT):
        return "拒绝：超出项目目录"
    if not fp.exists():
        return f"文件不存在：{file_name}"
    return fp.read_text(encoding="utf-8")

@tool
def run_go_test() -> str:
    """在项目根目录执行 go test -v，返回输出"""
    result = subprocess.run(
        ["go", "test", "-v"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True
    )
    return f"returncode: {result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"

@tool
def write_file(file_name: str, content: str) -> str:
    """覆盖写入项目内文件，谨慎使用"""
    fp = (PROJECT_ROOT / file_name).resolve()
    if not fp.is_relative_to(PROJECT_ROOT):
        return "拒绝：超出项目目录"
    fp.write_text(content, encoding="utf-8")
    return f"已写入 {file_name}"

tools = [read_file, run_go_test, write_file]
llm_with_tools = llm.bind_tools(tools)

# -------- 节点 --------
def agent(state: MessagesState):
    resp = llm_with_tools.invoke(state["messages"])
    return {"messages": [resp]}

def tool_node(state: MessagesState):
    from langgraph.prebuilt import ToolNode
    tool_node = ToolNode(tools)
    return tool_node.invoke(state)

# -------- 路由：是否继续调用工具 --------
def should_continue(state: MessagesState):
    last_msg = state["messages"][-1]
    if hasattr(last_msg, "tool_calls") and last_msg.tool_calls:
        return "tools"
    return "__end__"

# -------- 构图 --------
builder = StateGraph(MessagesState)
builder.add_node("agent", agent)
builder.add_node("tools", tool_node)
builder.add_edge("__start__", "agent")
builder.add_conditional_edges("agent", should_continue)
builder.add_edge("tools", "agent")

graph = builder.compile()

# -------- 启动，给它和 TRAE 一样的任务 --------
if __name__ == "__main__":
    user_prompt = """
你是代码 Agent。任务：修复 Divide 函数，除数为 0 时返回 error，不要 panic。
流程：
1. 先阅读 math.go 和 math_test.go
2. 分析问题
3. 修改代码
4. 执行 go test 验证
5. 如果测试失败，基于报错继续修正
不要直接提交 git。
"""
    for event in graph.stream({"messages": [("user", user_prompt)]}, stream_mode="values"):
        for msg in event["messages"]:
            msg.pretty_print()