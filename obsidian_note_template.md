---
title: 論文タイトル
tags: [paper, analysis]
created: {{date:YYYY-MM-DD HH:mm:ss}}
---

### 文献の PDF
[ZoteroLink](zotero://select/library/items/XXXXXX)
[DOI](https://doi.org/XX.XXXX/XXXXXX)
[文献のホームページ](https://doi.org/XX.XXXX/XXXXXX)
[Full Text PDF](file:///path/to/your/paper.pdf)

```dataviewjs
const { exec } = require('child_process');
const { promisify } = require('util');
const execAsync = promisify(exec);

const button = dv.el('button', '📄 この論文を分析');
button.onclick = async () => {
    try {
        // "Full Text PDF"リンクからPDFパスを抽出
        const currentFile = app.workspace.getActiveFile();
        const content = await app.vault.read(currentFile);

        // file://で始まるPDFリンクを検索
        const pdfLinkMatch = content.match(/\[Full Text PDF\]\(file:\/\/([^)]+\.pdf)\)/);

        if (!pdfLinkMatch) {
            new Notice('❌ Full Text PDFリンクが見つかりません', 3000);
            return;
        }

        const pdfPath = decodeURIComponent(pdfLinkMatch[1]);

        new Notice('📝 分析中...', 10000);

        // PaperAnalyzerを使用してPDF分析を実行
        // 必要に応じてworkingDirのパスを変更してください
        const workingDir = '/Users/chika/codes/work/opaperidian';
        const cmd = `cd ${workingDir} && uv run python paper_analyzer.py "${pdfPath}" --language ja --system-prompt prompts/system_prompt.md`;

        const { stdout, stderr } = await execAsync(cmd);

        if (stderr && stderr.includes('ERROR:')) {
            new Notice('❌ エラー: ' + stderr, 7000);
            return;
        }

        // 分析結果をノートの最後に追加
        const analysisResult = stdout.trim();
        const separator = '\n\n---\n\n## 📊 論文分析結果\n\n';
        const newContent = content + separator + analysisResult;

        await app.vault.modify(currentFile, newContent);

        new Notice('✅ 分析完了！結果をノートに追加しました', 3000);

        // ノートの最後にスクロール（より安全な方法）
        try {
            // プラグインの干渉を避けてエディタを直接取得
            const activeLeaf = app.workspace.activeLeaf;
            if (activeLeaf && activeLeaf.view && activeLeaf.view.editor) {
                const editor = activeLeaf.view.editor;
                const lastLine = editor.lastLine();
                editor.setCursor(lastLine, 0);
                // スクロールを少し遅延させる
                setTimeout(() => {
                    editor.scrollIntoView({from: {line: lastLine, ch: 0}, to: {line: lastLine, ch: 0}}, true);
                }, 100);
            }
        } catch (scrollError) {
            // スクロールエラーは無視（分析結果は既に追加済み）
            console.log('スクロール処理をスキップ:', scrollError.message);
        }

    } catch (error) {
        new Notice('❌ エラー: ' + error.message, 7000);
        console.error('分析エラー:', error);
    }
};
```
