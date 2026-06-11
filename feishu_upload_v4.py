"""
feishu_upload_v4.py — 使用 Lark SDK 创建带原生表格的飞书文档
"""
import json, sys, io
from pathlib import Path

if sys.stdout.encoding != 'utf-8':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

BASE_DIR = Path(__file__).parent

import lark_oapi as lark
from lark_oapi.api.docx.v1 import *


def get_client():
    cfg = json.loads((BASE_DIR / "feishu_config.json").read_text(encoding='utf-8'))
    return lark.Client.builder() \
        .app_id(cfg["app_id"]) \
        .app_secret(cfg["app_secret"]) \
        .log_level(lark.LogLevel.INFO) \
        .build()


def text_block(content, bold=False):
    """创建文本块"""
    elements = [TextElement.builder()
        .text_run(TextRun.builder()
            .content(content)
            .text_element_style(TextElementStyle.builder().bold(bold).build() if bold else None)
            .build())
        .build()]
    return Block.builder().block_type(2).text(Text.builder().elements(elements).build()).build()


def heading_block(text, level=1):
    """创建标题块 (H1=3, H2=4, H3=5)"""
    bt = 3 if level == 1 else 4 if level == 2 else 5
    h = Heading1.builder() if level == 1 else Heading2.builder() if level == 2 else Heading3.builder()
    h.elements([TextElement.builder()
        .text_run(TextRun.builder().content(text).build()).build()])
    return Block.builder().block_type(bt).heading1(h.build() if level==1 else None).build()


def build_table_rows(client, doc_id, parent_id, headers, rows):
    """
    创建表格: 先创建空Table, 再逐个填充Cell
    """
    n_rows = len(rows) + 1
    n_cols = len(headers)

    # Step 1: 创建空表格
    table_prop = TableProperty.builder().row_size(n_rows).column_size(n_cols).build()
    table_block = Block.builder().block_type(31).table(Table.builder().property(table_prop).build()).build()

    req = CreateDocumentBlockChildrenRequest.builder() \
        .document_id(doc_id) \
        .block_id(parent_id) \
        .request_body(CreateDocumentBlockChildrenRequestBody.builder()
            .children([table_block]).index(-1).build()) \
        .build()

    resp = client.docx.v1.document_block_children.create(req)
    if not resp.success():
        print(f"  [表格创建失败] {resp.code}: {resp.msg}")
        return False

    # 获取表格的子块(单元格ID列表)
    # 需要获取文档所有块来找到单元格
    get_req = GetDocumentBlockRequest.builder() \
        .document_id(doc_id) \
        .block_id(parent_id) \
        .document_revision_id(-1) \
        .build()
    get_resp = client.docx.v1.document_block.get(get_req)

    children_ids = get_resp.data.block.children if get_resp.success() else []

    # 最新的表格块在最末尾
    if children_ids:
        table_block_id = children_ids[-1]

        # 获取表格块的子块(单元格)
        cell_req = GetDocumentBlockRequest.builder() \
            .document_id(doc_id) \
            .block_id(table_block_id) \
            .document_revision_id(-1) \
            .build()
        cell_resp = client.docx.v1.document_block.get(cell_req)

        if cell_resp.success() and cell_resp.data.block.children:
            cell_ids = cell_resp.data.block.children

            # Step 2: 填充表头(第一行)
            for j in range(n_cols):
                if j < len(cell_ids):
                    _fill_cell(client, doc_id, cell_ids[j], headers[j], bold=True)

            # Step 3: 填充数据行
            for i, row in enumerate(rows):
                for j in range(n_cols):
                    idx = (i + 1) * n_cols + j
                    if idx < len(cell_ids):
                        _fill_cell(client, doc_id, cell_ids[idx], str(row[j]))
            return True
    return False


def _fill_cell(client, doc_id, cell_id, content, bold=False):
    """向单元格填充文本"""
    # 先清空单元格，再写入文本
    elements = [TextElement.builder()
        .text_run(TextRun.builder()
            .content(content)
            .text_element_style(TextElementStyle.builder().bold(bold).build() if bold else None)
            .build())
        .build()]
    text = Text.builder().elements(elements).build()

    # 更新单元格内容
    update_req = UpdateDocumentBlockRequest.builder() \
        .document_id(doc_id) \
        .block_id(cell_id) \
        .document_revision_id(-1) \
        .request_body(UpdateDocumentBlockRequestBody.builder()
            .update_text_elements(UpdateTextElementsRequest.builder()
                .elements(elements).build())
            .build()) \
        .build()

    client.docx.v1.document_block.update(update_req)


def create_simple_table_doc(client, title, content_blocks):
    """创建一个包含表格和文本的文档"""
    # 创建文档
    create_req = CreateDocumentRequest.builder() \
        .request_body(CreateDocumentRequestBody.builder().title(title).build()) \
        .build()
    resp = client.docx.v1.document.create(create_req)
    if not resp.success():
        print(f"  创建文档失败: {resp.code} {resp.msg}")
        return None
    doc_id = resp.data.document.document_id

    # 分批写入内容块
    for i in range(0, len(content_blocks), 40):
        batch = content_blocks[i:i+40]
        req = CreateDocumentBlockChildrenRequest.builder() \
            .document_id(doc_id).block_id(doc_id) \
            .request_body(CreateDocumentBlockChildrenRequestBody.builder()
                .children(batch).index(-1).build()) \
            .build()
        r = client.docx.v1.document_block_children.create(req)
        if not r.success():
            print(f"  写入第{i}批失败: {r.code}")
            continue
    return doc_id


def fill_cells_after_create(client, doc_id, table_info_list):
    """
    创建完文档后，获取所有block找到表格，然后填充单元格
    table_info_list: [(headers, rows), ...] — 按表格在文档中的顺序
    """
    # 获取所有块
    all_blocks = []
    page_token = None
    while True:
        req = GetDocumentBlockListRequest.builder() \
            .document_id(doc_id).document_revision_id(-1).page_size(500).build()
        if page_token: req.page_token = page_token
        resp = client.docx.v1.document_block.list(req)
        if resp.success():
            all_blocks.extend(resp.data.items)
            if not resp.data.has_more: break
            page_token = resp.data.page_token
        else:
            break

    # 找到所有表格块(block_type 31)
    tables = [b for b in all_blocks if b.block_type == 31]
    print(f"  找到 {len(tables)} 个表格")

    for ti, (headers, rows) in enumerate(table_info_list):
        if ti >= len(tables):
            print(f"  [WARN] 表格{ti}不存在")
            continue
        table_block = tables[ti]
        cell_ids = table_block.children or []
        n_cols = len(headers)
        print(f"  表格{ti}: {len(cell_ids)} 个单元格, {n_cols} 列")

        # 填充表头
        for j in range(n_cols):
            if j < len(cell_ids):
                _fill_cell(client, doc_id, cell_ids[j], headers[j], bold=True)

        # 填充数据
        for i, row in enumerate(rows):
            for j in range(n_cols):
                idx = (i + 1) * n_cols + j
                if idx < len(cell_ids):
                    _fill_cell(client, doc_id, cell_ids[idx], str(row[j]))


def main():
    client = get_client()
    links = json.loads((BASE_DIR / "feishu_links.json").read_text(encoding='utf-8'))

    print("=" * 60)
    print("  V4: Lark SDK 原生表格上传")
    print("=" * 60)

    # ====== 文档1: 夺冠概率排名 (带表格) ======
    print("\n[1/3] 夺冠概率排名...")
    tournament = json.loads((BASE_DIR / "hybrid_tournament_simulation.json").read_text(encoding='utf-8'))
    tteams = sorted(tournament["tournament_results"], key=lambda x: x["champion_prob"], reverse=True)

    blocks1 = [
        heading_block("🏆 2026世界杯夺冠概率 TOP 24", 1),
        text_block("混合模型: 克莱门特(40%) + Claude(60%)，已删除叙事偏见"),
        text_block(f"模拟: {tournament['methodology']['iterations']:,} 次蒙特卡洛"),
        text_block(""),
    ]

    # 表格: 文本占位 → 后面替换
    headers1 = ["排名", "球队", "组", "夺冠", "进决赛", "进四强", "进八强"]
    rows1 = []
    for i, t in enumerate(tteams[:24], 1):
        rows1.append([str(i), t["name_cn"], t["group"],
                      f"{t['champion_prob']:.1f}%", f"{t['final_prob']:.1f}%",
                      f"{t['semi_prob']:.1f}%", f"{t['quarter_prob']:.1f}%"])

    # 创建表格
    table_prop = TableProperty.builder().row_size(len(rows1)+1).column_size(len(headers1)).build()
    table_block = Block.builder().block_type(31).table(Table.builder().property(table_prop).build()).build()
    blocks1.append(table_block)
    blocks1.append(text_block(""))
    blocks1.append(text_block("生成: 2026-06-10 | Claude AI + 混合预测引擎"))

    doc_id1 = create_simple_table_doc(client, "🏆 夺冠概率排名(表格版)", blocks1)
    if doc_id1:
        fill_cells_after_create(client, doc_id1, [(headers1, rows1)])
        url1 = f"https://bytedance.feishu.cn/docx/{doc_id1}"
        links["夺冠排名V4"] = url1
        print(f"  ✓ {url1}")

    # ====== 文档2: 小组积分预测 (12个表格) ======
    print("\n[2/3] 小组积分预测...")
    preds = json.loads((BASE_DIR / "hybrid_predictions.json").read_text(encoding='utf-8'))

    blocks2 = [
        heading_block("📊 各小组积分预测", 1),
        text_block("混合模型 | 基于72场比分预测计算积分"),
        text_block(""),
    ]

    # 预计算所有小组
    groups = {}
    for p in preds["predictions"]:
        g = p["group"]
        if g not in groups: groups[g] = []
        groups[g].append(p)

    all_table_info = []
    for g in "ABCDEFGHIJKL":
        blocks2.append(heading_block(f"Group {g}", 2))

        table = {}
        for p in groups[g]:
            h, a = p["home"], p["away"]
            gh, ga = map(int, p["score"].split("-"))
            for t in [h, a]:
                if t not in table:
                    table[t] = {"pts": 0, "gf": 0, "ga": 0, "p": 0, "w": 0, "d": 0, "l": 0}
            table[h]["gf"] += gh; table[h]["ga"] += ga; table[h]["p"] += 1
            table[a]["gf"] += ga; table[a]["ga"] += gh; table[a]["p"] += 1
            if gh > ga: table[h]["pts"] += 3; table[h]["w"] += 1; table[a]["l"] += 1
            elif ga > gh: table[a]["pts"] += 3; table[a]["w"] += 1; table[h]["l"] += 1
            else: table[h]["pts"] += 1; table[a]["pts"] += 1; table[h]["d"] += 1; table[a]["d"] += 1
        for t in table: table[t]["gd"] = table[t]["gf"] - table[t]["ga"]
        st = sorted(table.items(), key=lambda x: (x[1]["pts"], x[1]["gd"], x[1]["gf"]), reverse=True)

        headers = ["#", "球队", "场", "胜", "平", "负", "进", "失", "±", "分"]
        rows = []
        for i, (name, s) in enumerate(st, 1):
            mk = "✅" if i <= 2 else "🟡"
            rows.append([f"{mk}{i}", name, str(s["p"]), str(s["w"]), str(s["d"]), str(s["l"]),
                        str(s["gf"]), str(s["ga"]), f"{s['gd']:+d}", str(s["pts"])])

        table_prop = TableProperty.builder().row_size(len(rows)+1).column_size(10).build()
        table_block = Block.builder().block_type(31).table(Table.builder().property(table_prop).build()).build()
        blocks2.append(table_block)
        blocks2.append(text_block(""))

        all_table_info.append((headers, rows))

    blocks2.append(text_block("生成: 2026-06-10 | Claude AI"))

    doc_id2 = create_simple_table_doc(client, "📊 小组积分预测(表格版)", blocks2)
    if doc_id2:
        fill_cells_after_create(client, doc_id2, all_table_info)
        url2 = f"https://bytedance.feishu.cn/docx/{doc_id2}"
        links["小组积分V4"] = url2
        print(f"  ✓ {url2}")

    # ====== 文档3: 72场比分 (精简版) ======
    print("\n[3/3] 72场比分预测...")

    blocks3 = [
        heading_block("⚽ 72场比分预测", 1),
        text_block("混合模型 | 泊松5000次/场 | 先定胜负再取最频比分"),
        text_block(""),
    ]

    # 按日期分组, 每天一个表格
    date_groups = {}
    for p in preds["predictions"]:
        d = p["date"]
        if d not in date_groups: date_groups[d] = []
        date_groups[d].append(p)

    match_table_info = []
    for date_str in sorted(date_groups):
        blocks3.append(heading_block(f"📅 {date_str}", 2))
        day_preds = date_groups[date_str]

        headers = ["组", "主队", "比分", "客队", "结果", "置信度"]
        rows = []
        for p in day_preds:
            icon = "🏠" if p["result"] == "主胜" else "🤝" if p["result"] == "平局" else "✈️"
            rows.append([p["group"], p["home"], p["score"], p["away"],
                        f"{icon} {p['result']}", f"{p['confidence']}%"])

        table_prop = TableProperty.builder().row_size(len(rows)+1).column_size(6).build()
        table_block = Block.builder().block_type(31).table(Table.builder().property(table_prop).build()).build()
        blocks3.append(table_block)
        blocks3.append(text_block(""))

        match_table_info.append((headers, rows))

    blocks3.append(text_block("生成: 2026-06-10 | Claude AI"))

    doc_id3 = create_simple_table_doc(client, "⚽ 72场比分预测(表格版)", blocks3)
    if doc_id3:
        fill_cells_after_create(client, doc_id3, match_table_info)
        url3 = f"https://bytedance.feishu.cn/docx/{doc_id3}"
        links["比分预测V4"] = url3
        print(f"  ✓ {url3}")

    (BASE_DIR / "feishu_links.json").write_text(
        json.dumps(links, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"\n[OK] V4 完成!")


if __name__ == "__main__":
    main()
