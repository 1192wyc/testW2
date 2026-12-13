from dotenv import load_dotenv
import os
from pathlib import Path

env_path = Path(__file__).parent / ".env"
print("尝试加载文件路径：", env_path)
print("文件存在？", env_path.exists())

loaded = load_dotenv(dotenv_path=env_path)
print("load_dotenv 返回：", loaded)

print("PROJECT_ROOT =", os.getenv("PROJECT_ROOT"))
print("BASE_URL     =", os.getenv("BASE_URL"))
print("MODEL_NAME   =", os.getenv("MODEL_NAME"))