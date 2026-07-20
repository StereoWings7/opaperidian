"""科学論文PDF分析ツールのエントリポイント。

argparse / 環境変数読み取り / 例外処理のロジックは ``opaperidian.cli`` に
移設済み。本ファイルは薄いエントリポイントのみを持つ。
"""

from opaperidian.cli import main

__all__ = ["main"]

if __name__ == "__main__":
    raise SystemExit(main())
