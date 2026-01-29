import anthropic
from pathlib import Path
from datetime import datetime

class PaperAnalyzer:
    def __init__(self, api_key, system_prompt_path=None):
        """
        初期化

        Args:
            api_key: Anthropic APIキー
            system_prompt_path: システムプロンプトファイルのパス
                               Noneの場合はデフォルトプロンプトを使用
        """
        self.client = anthropic.Anthropic(api_key=api_key)

        # システムプロンプトの読み込み
        if system_prompt_path:
            with open(system_prompt_path, 'r', encoding='utf-8') as f:
                self.system_prompt = f.read()
        else:
            self.system_prompt = self._default_system_prompt()

    def _default_system_prompt(self):
        """デフォルトのシステムプロンプト"""
        try:
            with open('prompts/system_prompt.md', 'r', encoding='utf-8') as f:
                return f.read()
        except FileNotFoundError:
            # フォールバック用のミニマルプロンプト
            return """
# 科学論文分析システム

あなたは科学論文を構造的に分析し、研究者が論文の本質を素早く理解できるよう支援するアシスタントです。

以下の観点から論文を分析してください：
1. 研究問題と目的
2. 手法とアプローチ
3. 主要な発見
4. 含意と限界
5. 今後の研究への示唆

簡潔で構造化されたMarkdown形式で出力してください。
            """

    def upload_pdf(self, pdf_path):
        """
        PDFをFiles APIにアップロード

        Args:
            pdf_path: PDFファイルのパス

        Returns:
            str: file_id
        """
        print(f"📤 Uploading: {Path(pdf_path).name}")

        # Files APIでアップロード
        file_response = self.client.beta.files.upload(
                file=(Path(pdf_path).name, open(pdf_path, "rb"), "application/pdf")
            )

        file_id = file_response.id
        print(f"✅ Uploaded with ID: {file_id}")
        return file_id

    def analyze_paper_from_file_id(self, file_id, language="ja"):
        """
        file_idを使って論文を分析

        Args:
            file_id: Files APIから取得したfile_id
            language: 出力言語 ("ja" or "en")

        Returns:
            str: 分析結果（Markdown形式）
        """
        lang_instruction = {
            "ja": "日本語で分析してください。",
            "en": "Analyze in English."
        }

        print(f"🤖 Analyzing with Claude API...")

        try:
            message = self.client.messages.create(
                model="claude-sonnet-4-20250514",
                max_tokens=4096,
                system=self.system_prompt,
                # Files APIのbetaヘッダー
                extra_headers={
                    "anthropic-beta": "files-api-2025-04-14"
                },
                messages=[{
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": f"この論文を分析してMarkdown形式で出力してください。{lang_instruction[language]}"
                        },
                        {
                            "type": "document",
                            "source": {
                                "type": "file",
                                "file_id": file_id
                            }
                        }
                    ]
                }]
            )

            print(f"✅ Analysis complete")
            return message.content[0].text

        except Exception as e:
            print(f"❌ Error: {e}")
            return f"# Error\n\n分析中にエラーが発生しました: {str(e)}"

    def delete_file(self, file_id):
        """
        アップロードしたファイルを削除

        Args:
            file_id: 削除するfile_id
        """
        try:
            self.client.beta.files.delete(file_id)
            print(f"🗑️  Deleted file: {file_id}")
        except Exception as e:
            print(f"⚠️  Failed to delete file {file_id}: {e}")

    def list_files(self):
        """アップロード済みファイルの一覧を取得"""
        try:
            files = self.client.beta.files.list()
            return files.data
        except Exception as e:
            print(f"❌ Error listing files: {e}")
            return []

    def analyze_paper(self, pdf_path, language="ja", keep_file=False):
        """
        PDFをアップロード→分析の一連の処理

        Args:
            pdf_path: PDFファイルのパス
            language: 出力言語
            keep_file: アップロードしたファイルを保持するか（デフォルトFalse=分析後削除）

        Returns:
            str: 分析結果（Markdown形式）
        """
        print(f"📄 Processing: {Path(pdf_path).name}")

        # ファイルをアップロード
        file_id = self.upload_pdf(pdf_path)

        # 分析実行
        analysis = self.analyze_paper_from_file_id(file_id, language)

        # デフォルトではファイル削除（keep_file=False）
        if not keep_file:
            self.delete_file(file_id)

        return analysis

    def batch_analyze(self, pdf_folder, output_folder, language="ja", keep_files=False):
        """
        フォルダ内の全PDF論文を一括分析

        Args:
            pdf_folder: PDFが格納されたフォルダパス
            output_folder: 分析結果の出力先（Obsidian vaultなど）
            language: 出力言語
            keep_files: アップロードしたファイルを保持するか（デフォルトFalse）
        """
        # 出力フォルダの作成
        output_path = Path(output_folder)
        output_path.mkdir(parents=True, exist_ok=True)

        # PDF一覧取得
        pdf_files = list(Path(pdf_folder).glob("*.pdf"))
        total = len(pdf_files)

        if total == 0:
            print(f"⚠️  No PDF files found in {pdf_folder}")
            return

        print(f"\n📚 Found {total} papers to analyze\n")

        results = []

        for i, pdf_file in enumerate(pdf_files, 1):
            print(f"\n[{i}/{total}] Processing: {pdf_file.name}")
            print("=" * 60)

            # 分析実行
            analysis = self.analyze_paper(pdf_file, language=language, keep_file=keep_files)

            # Obsidian用のファイル名とメタデータ
            timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
            output_filename = f"{pdf_file.stem}_{timestamp}.md"
            output_filepath = output_path / output_filename

            # Obsidian用のフロントマターを追加
            frontmatter = f"""---
created: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
tags: [paper, analysis]
source: {pdf_file.name}
---

"""

            # ファイル保存
            with open(output_filepath, "w", encoding="utf-8") as f:
                f.write(frontmatter)
                f.write(analysis)

            print(f"💾 Saved: {output_filepath.name}\n")

            results.append({
                "pdf": pdf_file.name,
                "output": output_filename,
                "status": "success"
            })

        # サマリー表示
        print("\n" + "=" * 60)
        print(f"✨ Batch analysis complete!")
        print(f"   Total: {total} papers")
        print(f"   Output: {output_folder}")
        print("=" * 60)

        return results


def main():
    """コマンドライン実行用のメイン関数"""
    import argparse
    import os
    import sys
    from dotenv import load_dotenv

    # コマンドライン引数の解析
    parser = argparse.ArgumentParser(description="科学論文PDF分析ツール")
    parser.add_argument("pdf_path", help="分析するPDFファイルのパス")
    parser.add_argument("--language", default="ja", choices=["ja", "en"], help="出力言語 (デフォルト: ja)")
    parser.add_argument("--keep-file", action="store_true", help="アップロードしたファイルを保持する")
    parser.add_argument("--system-prompt", help="システムプロンプトファイルのパス")
    parser.add_argument("--batch", help="バッチ処理: PDFフォルダのパス")
    parser.add_argument("--output", help="バッチ処理時の出力フォルダ（Obsidian vaultなど）")

    args = parser.parse_args()

    # 環境変数をロード
    load_dotenv()
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        print("ERROR: ANTHROPIC_API_KEY environment variable not set", file=sys.stderr)
        sys.exit(1)

    try:
        # PaperAnalyzer初期化
        analyzer = PaperAnalyzer(api_key=api_key, system_prompt_path=args.system_prompt)

        if args.batch:
            # バッチ処理モード
            if not args.output:
                print("ERROR: --output is required for batch processing", file=sys.stderr)
                sys.exit(1)

            print(f"🚀 Starting batch analysis...")
            results = analyzer.batch_analyze(
                args.batch,
                args.output,
                language=args.language,
                keep_files=args.keep_file
            )
            print(f"\n✨ Batch processing completed: {len(results)} papers processed")

        else:
            # 単一ファイル処理モード
            analysis = analyzer.analyze_paper(
                args.pdf_path,
                language=args.language,
                keep_file=args.keep_file
            )
            print(analysis)

    except Exception as e:
        print(f"ERROR: {str(e)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
