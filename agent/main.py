import os
import subprocess
import difflib
from pathlib import Path
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langgraph.graph import StateGraph, MessagesState, START, END
from langgraph.prebuilt import ToolNode
from langchain_core.tools import tool

# ========= 配置 =========
BASE_URL = "https://api.deepseek.com"
MODEL_NAME = "deepseek-v4-pro"
PROJECT_ROOT = Path(r"D:\GolangProjects\src\testW2").resolve()
MAX_ROUND = 8
ALLOWED = {"math.go", "math_test.go", "go.mod"}

load_dotenv()

llm = ChatOpenAI(
    model=MODEL_NAME,
    base_url=BASE_URL,
    api_key=os.getenv("DEEPSEEK_API_KEY")
)

# ========= Git 工具（B1 优化版） =========
def run_git(cmd: list[str]) -> tuple[int, str, str]:
    res = subprocess.run(
        cmd,
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True
    )
    return res.returncode, res.stdout, res.stderr

def git_make_snapshot() -> str:
    """创建 stash 快照，返回 stash id，失败抛异常"""
    code, out, err = run_git(["git", "stash", "push", "-m", "agent-b1-snapshot"])
    if code != 0:
        raise RuntimeError(f"git stash push 失败: {err}")
    c, o, e = run_git(["git", "stash", "list"])
    if c != 0 or not o.strip():
        return ""
    first_line = o.splitlines()[0]
    stash_id = first_line.split(":")[0]
    print(f"[GIT] 快照创建成功：{stash_id}")
    return stash_id

def git_rollback(stash_id: str):
    """使用 apply 而不是 pop；成功之后再 drop，冲突则不删除 stash，告警"""
    if not stash_id:
        print("[GIT] 无快照 ID，跳过回滚")
        return
    code, out, err = run_git(["git", "stash", "apply", stash_id])
    if code != 0:
        print(f"[WARN] stash apply 失败，可能冲突：\n{err}")
        return
    # apply 成功，清理这条 stash
    run_git(["git", "stash", "drop", stash_id])
    print(f"[GIT] 已回滚并丢弃快照 {stash_id}")

def test_go_pass() -> bool:
    """独立判定测试结果，不依赖 LLM 输出"""
    res = subprocess.run(
        ["go", "test"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True
    )
    return res.returncode == 0

# ========= 辅助 patch 函数 =========
def apply_patch_text(src: str, old: str, new: str) -> str:
    if old not in src:
        raise ValueError("待替换片段不存在，无法 patch")
    return src.replace(old, new)

# ========= Agent 工具 =========
@tool
def read_file(filename: str) -> str:
    if filename not in ALLOWED:
        return f"拒绝访问：{filename}"
    fp = (PROJECT_ROOT / filename).resolve()
    if not fp.is_relative_to(PROJECT_ROOT):
        return "路径越界"
    return fp.read_text(encoding="utf-8")

@tool
def run_go_test_v() -> str:
    res = subprocess.run(
        ["go", "test", "-v"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True
    )
    return f"rc={res.returncode}\nstdout:\n{res.stdout}\nstderr:\n{res.stderr}"

@tool
def patch_file(filename: str, old_snippet: str, new_snippet: str) -> str:
    if filename not in ALLOWED:
        return f"拒绝修改：{filename}"
    fp = (PROJECT_ROOT / filename).resolve()
    if not fp.is_relative_to(PROJECT_ROOT):
        return "路径越界"
    src = fp.read_text(encoding="utf-8")
    try:
        updated = apply_patch_text(src, old_snippet, new_snippet)
        fp.write_text(updated, encoding="utf-8")
        diff = "".join(difflib.unified_diff(src.splitlines(True), updated.splitlines(True)))
        return f"patch ok, diff:\n{diff}"
    except Exception as e:
        return f"patch 失败：{e}"

tools = [read_file, run_go_test_v, patch_file]
llm_with_tools = llm.bind_tools(tools)

def agent_node(state: MessagesState):
    msg_count = sum(1 for m in state["messages"] if getattr(m, "type", None) == "ai" and m.additional_kwargs.get("tool_calls"))
    if msg_count >= MAX_ROUND:
        return {"messages": [{"role": "ai", "content": "达到最大轮次，停止修复"}]}
    resp = llm_with_tools.invoke(state["messages"])
    return {"messages": [resp]}

tool_node = ToolNode(tools)

def route(state: MessagesState):
    last = state["messages"][-1]
    if hasattr(last, "tool_calls") and last.tool_calls:
        return "tools"
    return END

graph = StateGraph(MessagesState)
graph.add_node("agent", agent_node)
graph.add_node("tools", tool_node)
graph.add_edge(START, "agent")
graph.add_conditional_edges("agent", route, ["tools", END])
graph.add_edge("tools", "agent")
runner = graph.compile()

# ========= 主入口 =========
if __name__ == "__main__":
    stash_id = ""
    try:
        stash_id = git_make_snapshot()

        user_prompt = """
你是 Go 代码修复 Agent。目标：修复 Divide 函数除零 panic。
规则：
1. 只允许操作 math.go, math_test.go, go.mod
2. 先读取文件，分析 bug
3. 使用 patch_file 修改，然后 run_go_test_v 验证
4. 测试通过就停止，不要继续多余修改
"""
        for event in runner.stream(
            {"messages": [("user", user_prompt)]},
            stream_mode="values"
        ):
            for m in event.get("messages", []):
                m.pretty_print()

        passed = test_go_pass()
        if passed:
            print("\n✅ 测试通过，保留本次修改")
        else:
            print("\n❌ 测试失败，执行回滚")
            git_rollback(stash_id)

    except Exception as e:
        print(f"\n💥 运行异常：{e}")
        if stash_id:
            print("[GIT] 异常触发回滚")
            git_rollback(stash_id)