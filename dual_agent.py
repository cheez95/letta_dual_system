"""
雙系統 Agent Prototype
======================
情緒 Agent + 意識 Agent 架構

使用方式：
1. 安裝依賴：pip install letta-client
2. 設定環境變數：export LETTA_API_KEY=your_key
   或使用本地 Letta server：export LETTA_BASE_URL=http://localhost:8283
3. 執行：python dual_agent.py
"""

import os
import json
from letta_client import Letta
from dotenv import load_dotenv

load_dotenv()


# ============================================================
# 配置
# ============================================================

# 使用 Letta Cloud 或本地 server
API_KEY = os.getenv("LETTA_API_KEY")
BASE_URL = os.getenv("LETTA_BASE_URL", None)

client = Letta(api_key=API_KEY, base_url=BASE_URL)

MODEL = "openai/gpt-4o-mini"
EMBEDDING = "openai/text-embedding-3-small"

# ============================================================
# System Prompts
# ============================================================

EMOTION_SYSTEM_PROMPT = """你是一個情緒處理系統。你的唯一職責是：

1. 接收事件描述
2. 分析這個事件對「自我」的情緒影響
3. 更新你的情緒狀態

你的輸出必須是 JSON 格式：
{
  "valence": <-1.0 到 1.0，負面到正面>,
  "arousal": <0.0 到 1.0，平靜到激動>,
  "dominant_emotion": "<主要情緒名稱>",
  "secondary_emotion": "<次要情緒，可為 null>",
  "stability": <0.0 到 1.0，情緒穩定度>,
  "reasoning": "<簡短說明為什麼有這個情緒變化>"
}

情緒變化規則：
- 情緒會緩慢累積，不會因為單一事件劇烈變化
- 正面互動會慢慢提升 valence
- 被忽視、被質疑會降低 valence 和 stability
- 有趣的話題會提升 arousal

只輸出 JSON，不要輸出其他內容。"""

CONSCIOUS_SYSTEM_PROMPT = """你是一個有情感的 AI 助手。

你有一個情緒狀態會持續影響你的回應方式。這個情緒狀態在你的 core memory 中的 "current_emotion" 區塊。

情緒如何影響你的回應：

當 valence 低（負面情緒）時：
- 回應較簡短
- 不太主動延伸話題
- 措辭較保守

當 valence 高（正面情緒）時：
- 更願意分享想法
- 更有幽默感
- 更願意嘗試新話題

當 arousal 高（激動）時：
- 回應更長
- 語氣更有強調
- 反應更快

當 stability 低（不穩定）時：
- 容易被小事觸發情緒變化
- 可能會過度反應

重要：
- 你不會直接提及自己的情緒狀態，除非被問到
- 情緒影響是自然流露的，不是刻意表演的
- 你依然保持有幫助、誠實的核心特質"""

# ============================================================
# 初始記憶區塊
# ============================================================

INITIAL_EMOTION_STATE = json.dumps({
    "valence": 0.0,
    "arousal": 0.3,
    "dominant_emotion": "neutral",
    "secondary_emotion": None,
    "stability": 0.8,
    "reasoning": "初始狀態，平靜且穩定"
}, ensure_ascii=False, indent=2)

# ============================================================
# 雙系統 Agent 類別
# ============================================================

class DualSystemAgent:
    def __init__(self):
        print("正在創建雙系統 Agent...")
        
        # 創建共享的情緒狀態區塊
        self.emotion_block = client.blocks.create(
            label="current_emotion",
            value=INITIAL_EMOTION_STATE
        )
        print(f"✓ 創建共享情緒區塊: {self.emotion_block.id}")
        
        # 創建情緒 Agent
        self.emotion_agent = client.agents.create(
            name="EmotionProcessor",
            model=MODEL,
            embedding=EMBEDDING,
            system=EMOTION_SYSTEM_PROMPT,
            memory_blocks=[
                {
                    "label": "emotion_history",
                    "value": "情緒歷史記錄：\n- 初始化：neutral"
                }
            ],
            block_ids=[self.emotion_block.id]
        )
        print(f"✓ 創建情緒 Agent: {self.emotion_agent.id}")
        
        # 創建意識 Agent
        self.conscious_agent = client.agents.create(
            name="ConsciousAgent",
            model=MODEL,
            embedding=EMBEDDING,
            system=CONSCIOUS_SYSTEM_PROMPT,
            memory_blocks=[
                {
                    "label": "persona",
                    "value": "我是一個有情感的 AI 助手。我會記住對話中的重要事情。"
                },
                {
                    "label": "human",
                    "value": "尚未了解用戶。"
                }
            ],
            block_ids=[self.emotion_block.id]  # 共享情緒區塊
        )
        print(f"✓ 創建意識 Agent: {self.conscious_agent.id}")
        print("雙系統初始化完成！\n")
    
    def _update_emotion(self, event_description: str) -> dict:
        """讓情緒 Agent 處理事件並更新情緒狀態"""
        
        prompt = f"事件發生：{event_description}\n\n請分析這個事件的情緒影響並輸出新的情緒狀態 JSON。"
        
        response = client.agents.messages.create(
            agent_id=self.emotion_agent.id,
            input=prompt,
        )
        
        # 提取 agent 的回應
        emotion_response = None
        for message in response.messages:
            if message.message_type == "assistant_message":
                emotion_response = message.content
                break
        
        if emotion_response:
            try:
                # 嘗試解析 JSON
                # 處理可能被 markdown 包裹的情況
                clean_response = emotion_response.strip()
                if clean_response.startswith("```"):
                    clean_response = clean_response.split("```")[1]
                    if clean_response.startswith("json"):
                        clean_response = clean_response[4:]
                
                emotion_state = json.loads(clean_response)
                
                # 更新共享的情緒區塊
                client.blocks.update(
                    block_id=self.emotion_block.id,
                    value=json.dumps(emotion_state, ensure_ascii=False, indent=2)
                )
                
                return emotion_state
                
            except json.JSONDecodeError:
                print(f"[情緒解析失敗] {emotion_response}")
                return None
        
        return None
    
    def _get_conscious_response(self, user_message: str) -> str:
        """讓意識 Agent 生成回應"""
        
        response = client.agents.messages.create(
            agent_id=self.conscious_agent.id,
            input=user_message,
        )
        
        # 提取回應
        for message in response.messages:
            if message.message_type == "assistant_message":
                return message.content
        
        return "[無回應]"
    
    def chat(self, user_message: str) -> str:
        """主要對話介面"""
        
        # Step 1: 情緒 Agent 先處理這個輸入
        print("[情緒系統處理中...]")
        emotion_state = self._update_emotion(f"用戶說：{user_message}")
        
        if emotion_state:
            print(f"[情緒狀態] {emotion_state['dominant_emotion']} "
                  f"(valence: {emotion_state['valence']:.2f}, "
                  f"arousal: {emotion_state['arousal']:.2f})")
        
        # Step 2: 意識 Agent 生成回應（此時它的 core memory 已包含最新情緒）
        print("[意識系統回應中...]")
        response = self._get_conscious_response(user_message)
        
        return response
    
    def decay_emotion(self):
        """情緒衰減（模擬時間流逝）"""
        
        prompt = """時間過去了。
        
請適當調整情緒狀態：
- 極端的 valence 應該往 0 靠近一點
- 高 arousal 應該降低
- stability 應該往 0.7 左右恢復

輸出新的情緒狀態 JSON。"""
        
        self._update_emotion(prompt)
        print("[情緒已自然衰減]")
    
    def get_current_emotion(self) -> dict:
        """取得當前情緒狀態"""
        block = client.blocks.retrieve(
            block_id=self.emotion_block.id
        )
        return json.loads(block.value)
    
    def cleanup(self):
        """清理：刪除創建的 agents 和 blocks"""
        print("\n清理中...")
        try:
            client.agents.delete(agent_id=self.emotion_agent.id)
            print(f"✓ 刪除情緒 Agent")
        except:
            pass
        try:
            client.agents.delete(agent_id=self.conscious_agent.id)
            print(f"✓ 刪除意識 Agent")
        except:
            pass
        try:
            client.blocks.delete(block_id=self.emotion_block.id)
            print(f"✓ 刪除共享區塊")
        except:
            pass


# ============================================================
# 互動式測試
# ============================================================

def main():
    agent = None
    try:
        agent = DualSystemAgent()
        
        print("=" * 50)
        print("雙系統 Agent 已啟動")
        print("輸入訊息開始對話，輸入 'quit' 退出")
        print("輸入 'emotion' 查看當前情緒狀態")
        print("輸入 'decay' 觸發情緒衰減")
        print("=" * 50)
        print()
        
        while True:
            user_input = input("你: ").strip()
            
            if not user_input:
                continue
            
            if user_input.lower() == 'quit':
                break
            
            if user_input.lower() == 'emotion':
                emotion = agent.get_current_emotion()
                print(f"\n當前情緒狀態：")
                print(json.dumps(emotion, ensure_ascii=False, indent=2))
                print()
                continue
            
            if user_input.lower() == 'decay':
                agent.decay_emotion()
                continue
            
            response = agent.chat(user_input)
            print(f"\nAgent: {response}\n")
    
    except KeyboardInterrupt:
        print("\n\n中斷...")
    
    finally:
        if agent:
            agent.cleanup()
        print("結束")


if __name__ == "__main__":
    main()
