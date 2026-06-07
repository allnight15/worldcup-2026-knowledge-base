"""
2026世界杯知识库 - 飞书上传统一脚本
使用飞书开放平台 API 将世界杯数据上传到飞书知识库

使用前请先配置飞书应用凭证:
  方法1: 设置环境变量
    set FEISHU_APP_ID=你的AppID
    set FEISHU_APP_SECRET=你的AppSecret

  方法2: 创建 feishu_config.json 配置文件
    {
      "app_id": "你的AppID",
      "app_secret": "你的AppSecret",
      "space_id": "可选-知识空间ID",
      "parent_node_token": "可选-父节点token"
    }

获取凭证步骤:
  1. 访问 https://open.feishu.cn 创建企业自建应用
  2. 获取 App ID 和 App Secret
  3. 添加权限: "云文档" > "创建文档" (docx:document:create)
     以及 wiki:wiki_node:create
  4. 发布应用并通过管理员审核
"""

import json
import os
import sys
import io

# 修复 Windows 终端 GBK 编码问题
if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    except Exception:
        pass

from pathlib import Path

# ============================================================
# 配置部分
# ============================================================

MARKDOWN_FILE = Path(__file__).parent / "2026世界杯知识库.md"
CONFIG_FILE = Path(__file__).parent / "feishu_config.json"


# ============================================================
# 认证 & 客户端
# ============================================================

class FeishuClient:
    """飞书 API 客户端"""

    BASE_URL = "https://open.feishu.cn/open-apis"

    def __init__(self, app_id: str, app_secret: str):
        self.app_id = app_id
        self.app_secret = app_secret
        self.access_token = None

    def get_tenant_token(self) -> str:
        """获取 tenant_access_token"""
        if self.access_token:
            return self.access_token

        resp = self._request("POST", "/auth/v3/tenant_access_token/internal",
                             body={"app_id": self.app_id, "app_secret": self.app_secret})
        self.access_token = resp.get("tenant_access_token")
        if not self.access_token:
            raise Exception(f"获取token失败: {resp}")
        return self.access_token

    def _request(self, method: str, path: str, body=None, params=None, content_type="application/json"):
        """发送 HTTP 请求到飞书 API"""
        import urllib.request
        import urllib.error

        # 自动获取 token（auth 接口自身不需要 token）
        if not self.access_token and "/auth/" not in path:
            self.get_tenant_token()

        url = f"{self.BASE_URL}{path}"
        if params:
            url += "?" + "&".join(f"{k}={v}" for k, v in params.items())

        headers = {}
        if self.access_token:
            headers["Authorization"] = f"Bearer {self.access_token}"

        data = None
        if body:
            if content_type == "application/json":
                data = json.dumps(body).encode("utf-8")
                headers["Content-Type"] = "application/json; charset=utf-8"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)

        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
                if result.get("code", -1) != 0:
                    raise Exception(f"API错误 [{result.get('code')}]: {result.get('msg')}")
                return result.get("data", result)
        except urllib.error.HTTPError as e:
            error_body = e.read().decode("utf-8")
            raise Exception(f"HTTP {e.code}: {error_body}")


# ============================================================
# Markdown -> 飞书文档块转换
# ============================================================

def convert_md_to_blocks(md_content: str) -> list[dict]:
    """
    将 Markdown 内容转换为飞书文档块 (Block) 格式
    飞书文档块类型参考:
      1=文本块, 2=段落, 3=H1, 4=H2, 5=H3, ...
      21=分割线, 27=表格, 31=代码块
    """
    blocks = []
    lines = md_content.split('\n')

    i = 0
    while i < len(lines):
        line = lines[i]

        # H1 标题
        if line.startswith('# ') and not line.startswith('## '):
            title = line[2:].strip()
            blocks.append({
                "block_type": 3,
                "heading1": {
                    "elements": [{"text_run": {"content": title}}],
                    "style": {}
                }
            })

        # H2 标题
        elif line.startswith('## '):
            title = line[3:].strip()
            blocks.append({
                "block_type": 4,
                "heading2": {
                    "elements": [{"text_run": {"content": title}}],
                    "style": {}
                }
            })

        # H3 标题
        elif line.startswith('### '):
            title = line[4:].strip()
            blocks.append({
                "block_type": 5,
                "heading3": {
                    "elements": [{"text_run": {"content": title}}],
                    "style": {}
                }
            })

        # Markdown 表格 (以 | 开头的行)
        elif line.startswith('|') and '|' in line[1:]:
            table_lines = []
            while i < len(lines) and lines[i].startswith('|'):
                table_lines.append(lines[i])
                i += 1
            i -= 1
            if table_lines:
                blocks.append(_make_text_block('\n'.join(table_lines)))

        # 分隔线
        elif line.strip() in ('---', '***', '--- ', '*** '):
            blocks.append({"block_type": 21})

        # 代码块（简化处理）
        elif line.strip().startswith('```'):
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith('```'):
                code_lines.append(lines[i])
                i += 1
            if code_lines:
                blocks.append(_make_text_block('\n'.join(code_lines)))

        # 空行 -> 空段落
        elif line.strip() == '':
            blocks.append({
                "block_type": 2,
                "text": {
                    "elements": [{"text_run": {"content": ""}}],
                    "style": {}
                }
            })

        # 普通段落
        else:
            blocks.append(_make_text_block(line))

        i += 1

    return blocks


def _make_text_block(text: str) -> dict:
    """创建飞书文本段落块"""
    return {
        "block_type": 2,
        "text": {
            "elements": [{"text_run": {"content": text}}],
            "style": {}
        }
    }


# ============================================================
# 核心上传功能
# ============================================================

def create_simple_doc(client: FeishuClient, md_file: Path) -> dict:
    """创建飞书文档并写入内容（不需要知识库权限）"""
    with open(md_file, 'r', encoding='utf-8') as f:
        content = f.read()

    print(f"[读取] {md_file}")
    print(f"[大小] {len(content)} 字符")

    # Step 1: 创建空文档
    title = "2026 FIFA 世界杯知识库"
    print(f"\n[创建] 飞书文档: {title}")

    resp = client._request("POST", "/docx/v1/documents", body={"title": title})
    doc_id = resp["document"]["document_id"]
    print(f"[成功] 文档ID: {doc_id}")

    # Step 2: 写入内容块
    blocks = convert_md_to_blocks(content)
    print(f"[内容] 共 {len(blocks)} 个内容块，开始写入...")

    batch_size = 50
    total_batches = (len(blocks) + batch_size - 1) // batch_size
    for batch_idx in range(0, len(blocks), batch_size):
        batch = blocks[batch_idx:batch_idx + batch_size]
        client._request(
            "POST",
            f"/docx/v1/documents/{doc_id}/blocks/{doc_id}/children",
            body={"children": batch, "index": -1}
        )
        current = min(batch_idx + batch_size, len(blocks))
        batch_num = batch_idx // batch_size + 1
        print(f"  [{batch_num}/{total_batches}] {current}/{len(blocks)} ({100*current//len(blocks)}%)")

    # 生成文档链接
    doc_url = f"https://bytedance.feishu.cn/docx/{doc_id}"
    print(f"\n[Done] 文档创建成功!")
    print(f"[Link] {doc_url}")

    return {"document_id": doc_id, "url": doc_url}


# ============================================================
# 诊断模式
# ============================================================

def diagnose(client: FeishuClient):
    """诊断飞书API连接和权限"""
    print("=" * 50)
    print("  飞书 API 连接诊断")
    print("=" * 50)

    # 1. 测试 token
    try:
        token = client.get_tenant_token()
        print(f"[OK] tenant_access_token 获取成功")
        print(f"     Token前缀: {token[:25]}...")
    except Exception as e:
        print(f"[FAIL] 获取token失败: {e}")
        return

    # 2. 测试文档创建权限
    try:
        resp = client._request("POST", "/docx/v1/documents",
                               body={"title": "_API诊断测试文档_"})
        test_doc_id = resp["document"]["document_id"]
        print(f"[OK] 文档创建权限正常")
        print(f"     测试文档ID: {test_doc_id}")
    except Exception as e:
        print(f"[FAIL] 文档创建失败: {e}")

    # 3. 测试知识库权限
    try:
        resp = client._request("GET", "/wiki/v2/spaces", params={"page_size": 20})
        spaces = resp.get("items", [])
        print(f"[OK] 知识库权限正常")
        print(f"     可用知识空间: {len(spaces)} 个")
        for s in spaces[:10]:
            print(f"     - {s.get('name', 'N/A')} (ID: {s.get('space_id', 'N/A')})")
    except Exception as e:
        print(f"[WARN] 知识库权限不可用: {e}")
        print(f"       将使用普通文档模式上传")

    print("=" * 50)


# ============================================================
# 主入口
# ============================================================

def main():
    print("=" * 60)
    print("  2026 FIFA 世界杯知识库 -> 飞书上传统一工具")
    print("=" * 60)

    # 1. 加载配置
    config = {}

    app_id = os.environ.get("FEISHU_APP_ID") or os.environ.get("LARK_APP_ID")
    app_secret = os.environ.get("FEISHU_APP_SECRET") or os.environ.get("LARK_APP_SECRET")

    if CONFIG_FILE.exists() and (not app_id or not app_secret):
        try:
            with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                config = json.load(f)
            app_id = app_id or config.get("app_id")
            app_secret = app_secret or config.get("app_secret")
        except Exception as e:
            print(f"[WARN] 读取配置文件失败: {e}")

    # 2. 检查凭证
    if not app_id or not app_secret:
        print("\n[ERR] 未配置飞书应用凭证!")
        print("\n请按以下步骤获取凭证:")
        print("  1. 访问 https://open.feishu.cn")
        print("  2. 创建企业自建应用")
        print("  3. 获取 App ID 和 App Secret")
        print("  4. 添加权限: docx:document, wiki:wiki_node")
        print("  5. 发布应用并通过审核")
        print("\n配置方式:")
        print("  A) 创建 feishu_config.json:")
        print('     {"app_id": "cli_xxx", "app_secret": "xxx"}')
        print("  B) 设置环境变量:")
        print("     set FEISHU_APP_ID=cli_xxx")
        print("     set FEISHU_APP_SECRET=xxx")
        print("=" * 60)
        return 1

    # 3. 初始化客户端
    print(f"\n[App] {app_id}")
    client = FeishuClient(app_id, app_secret)

    # 4. 选择操作模式
    if len(sys.argv) > 1:
        mode = sys.argv[1]
    else:
        mode = "upload"

    if mode == "diagnose":
        diagnose(client)
        return 0

    # 5. 上传文档
    if not MARKDOWN_FILE.exists():
        print(f"\n[ERR] 知识库文件不存在: {MARKDOWN_FILE}")
        return 1

    print("\n[模式] 文档模式上传")
    result = create_simple_doc(client, MARKDOWN_FILE)

    print("\n" + "=" * 60)
    print(f"  完成! 文档链接: {result.get('url', 'N/A')}")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
