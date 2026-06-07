"""
2026世界杯知识库 - 飞书文档上传（使用 Lark SDK）
"""
import json
import os
import sys
import io

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

from pathlib import Path
import lark_oapi as lark
from lark_oapi.api.docx.v1 import *

# ============================================================
CONFIG_FILE = Path(__file__).parent / "feishu_config.json"
MARKDOWN_FILE = Path(__file__).parent / "2026世界杯知识库.md"
# ============================================================


def load_config():
    """加载飞书配置"""
    app_id = os.environ.get("FEISHU_APP_ID")
    app_secret = os.environ.get("FEISHU_APP_SECRET")

    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
            config = json.load(f)
        app_id = app_id or config.get("app_id")
        app_secret = app_secret or config.get("app_secret")

    if not app_id or not app_secret:
        print("[ERR] 未找到飞书凭证!")
        sys.exit(1)

    return app_id, app_secret


def create_client(app_id, app_secret):
    """创建飞书客户端"""
    return lark.Client.builder() \
        .app_id(app_id) \
        .app_secret(app_secret) \
        .log_level(lark.LogLevel.INFO) \
        .build()


def md_to_docx_blocks(content: str) -> list:
    """
    将 Markdown 转换为飞书 Docx Block 列表
    统一使用文本块(block_type=2)，确保兼容性
    """
    blocks = []
    lines = content.split('\n')

    for line in lines:
        stripped = line.strip()

        # 跳过分隔符语法行（表格的 |---|---| 行）
        if stripped.startswith('|---') or stripped.startswith('| :--'):
            continue

        # 分隔线 -> 空行
        if stripped in ('---', '***'):
            blocks.append(_text_block(''))
            continue

        # H1/H2/H3 标题 -> 保留原始 Markdown 标记作为文本
        if line.startswith('## '):
            blocks.append(_text_block('**' + line[3:].strip() + '**'))
        elif line.startswith('# '):
            blocks.append(_text_block('**' + line[2:].strip() + '**'))
        else:
            blocks.append(_text_block(line))

    return blocks


def _text_block(content: str) -> Block:
    """创建普通文本块"""
    return Block.builder() \
        .block_type(2) \
        .text(Text.builder()
            .elements([TextElement.builder()
                .text_run(TextRun.builder().content(content).build())
                .build()])
            .build()) \
        .build()


def upload_document(client: lark.Client, md_file: Path) -> dict:
    """上传 Markdown 文档到飞书"""
    with open(md_file, 'r', encoding='utf-8') as f:
        content = f.read()

    print(f"[读取] {md_file}")
    print(f"[大小] {len(content)} 字符\n")

    # Step 1: 创建文档
    title = "2026 FIFA 世界杯知识库"
    print(f"[创建] 文档: {title}")

    create_req = CreateDocumentRequest.builder() \
        .request_body(CreateDocumentRequestBody.builder()
            .title(title)
            .build()) \
        .build()

    create_resp = client.docx.v1.document.create(create_req)
    if not create_resp.success():
        print(f"[FAIL] 创建文档失败: {create_resp.code} {create_resp.msg}")
        sys.exit(1)

    doc = create_resp.data.document
    doc_id = doc.document_id
    print(f"[成功] 文档ID: {doc_id}")

    # Step 2: 转换为飞书 Block
    blocks = md_to_docx_blocks(content)
    print(f"[内容] 共 {len(blocks)} 个内容块\n")

    # Step 3: 分批写入
    batch_size = 40
    total = (len(blocks) + batch_size - 1) // batch_size

    for batch_idx in range(total):
        start = batch_idx * batch_size
        end = min(start + batch_size, len(blocks))
        batch = blocks[start:end]

        req = CreateDocumentBlockChildrenRequest.builder() \
            .document_id(doc_id) \
            .block_id(doc_id) \
            .request_body(CreateDocumentBlockChildrenRequestBody.builder()
                .children(batch)
                .index(-1)
                .build()) \
            .build()

        resp = client.docx.v1.document_block_children.create(req)
        if not resp.success():
            print(f"[FAIL] 写入第{batch_idx+1}批失败: {resp.code} {resp.msg}")
            print(f"       文档已创建但内容不完整: {doc_id}")
            # 继续尝试写入剩余部分
            continue

        progress = end
        pct = 100 * progress // len(blocks)
        bar = '#' * (pct // 5) + '-' * (20 - pct // 5)
        print(f"  [{bar}] {progress}/{len(blocks)} ({pct}%)")

    doc_url = f"https://bytedance.feishu.cn/docx/{doc_id}"
    print(f"\n{'='*60}")
    print(f"  [DONE] 世界杯知识库上传完成!")
    print(f"  [LINK] {doc_url}")
    print(f"{'='*60}")

    return {"document_id": doc_id, "url": doc_url}


def main():
    print("=" * 60)
    print("  2026世界杯知识库 -> 飞书文档上传")
    print("=" * 60)

    app_id, app_secret = load_config()
    print(f"[App] {app_id}\n")

    client = create_client(app_id, app_secret)

    if not MARKDOWN_FILE.exists():
        print(f"[ERR] 文件不存在: {MARKDOWN_FILE}")
        sys.exit(1)

    upload_document(client, MARKDOWN_FILE)


if __name__ == "__main__":
    main()
