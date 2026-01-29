from paper_analyzer import PaperAnalyzer
import os
from dotenv import load_dotenv

def main():
    # .envファイルから環境変数をロード
    load_dotenv()
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY environment variable not set")

    # 分析器の初期化
    analyzer = PaperAnalyzer(
        api_key=api_key,
        system_prompt_path="prompts/system_prompt.md"
    )

    # バッチ分析実行（分析後にファイルを削除）
    results = analyzer.batch_analyze(
        pdf_folder="papers/",
        # output_folder="vault/Papers/",
        output_folder="papers/",
        language="ja",
        keep_files=False
    )

    # 結果の確認
    print("\n📊 Analysis Results:")
    for r in results:
        print(f"  ✓ {r['pdf']} → {r['output']}")

if __name__ == "__main__":
    main()
