import json
from openai import OpenAI
from rag import rag   # ← MSD RAG

client = OpenAI()

# --------------------------
# ペルソナ読み込み
# --------------------------
with open("persona.json", "r", encoding="utf-8") as f:
    persona = json.load(f)

history = [persona]

# --------------------------
# Utility
# --------------------------
def save_history():
    with open("history.json", "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)

def add(role, content):
    history.append({"role": role, "content": content})

MEDICAL_KEYWORDS = (
    "相談","症状", "病気", "原因", "治療", "診断", "薬","医療",
    "痛み", "発熱", "出血", "吐き気", "不安","悪寒","支障","眩暈","違和感"
)

def is_medical_question(text: str) -> bool:
    return any(k in text for k in MEDICAL_KEYWORDS)

# --------------------------
# チャット関数（RAG統合）
# --------------------------
def chat(user_message):
    add("user", user_message)

    messages = history

    if is_medical_question(user_message):
        rag_context = rag(user_message)

        messages = history + [
            {
                "role": "system",
                "content": f"""
以下は信頼できる医学情報（MSDマニュアル家庭版）に基づく参考情報です。
必ずこの情報を尊重しつつ、ペルソナに従って自然な日本語で回答してください。

【医学的参考情報】
{rag_context}
"""
            }
        ]

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=messages,
        temperature=0.4
    )

    assistant_msg = response.choices[0].message.content
    add("assistant", assistant_msg)
    save_history()
    return assistant_msg

if __name__ == "__main__":
    print("チャットを開始します（終了するには exit または quit）")

    while True:
        user_input = input("You: ")

        if user_input.lower() in ("exit", "quit"):
            print("チャットを終了します")
            break

        assistant_output = chat(user_input)
        print("Assistant:", assistant_output)