# DoujinDigDatabase（digjindb）

**同人音乐展会专辑数据库** · https://www.digjindb.top

按展会整理同人音乐专辑，记录专辑、社团、艺人、曲目、封面与发售信息。
纯 Python 标准库实现，零第三方依赖。

---

## 功能

- **专辑** —— 标题（原名 / 罗马音）、社团、艺人、发售日、展会、展位、品番、
  价格、多碟曲目、封面与附图、制作人员、外链、简介
- **展会** —— 两级结构：系列（缩写 / 全称 / LOGO / wiki）+ 会次
- **社团 / 艺人** —— 独立词条；社团含活动类型、活动状态、成员、徽标；
  艺人含成员档案、组织归属、人际关系、头像。均为卡片式编辑
- **搜索** —— 标题 / 社团 / 艺人 / 曲目 / 编号 / 碟名全文检索
- **用户** —— 注册、邮箱验证、收藏、关注、评论、修订历史
- **编辑** —— 表格化编辑，曲目与制作人员可整段粘贴，草稿自动存本地
- **数据看板** —— `/dashboard`，仅站务可见

---

## 运行

```bash
python -m dddb init                              # 建目录与默认配置
python -m dddb public --root . --port 8940       # 起服务
```

生产环境前面放反向代理（Caddy / Nginx）。

```toml
[public]
sessions_db = "data/sessions.sqlite3"
base_url = "https://www.digjindb.top"
behind_proxy = true
```

---

## 目录

```
dddb/
  public/           Web 层（页面、路由、模板、鉴权）
    site.py         路由与请求处理
    templates.py    页面模板
    data.py         只读数据访问
    auth.py         会话与 CSRF
    users.py        用户与权限
    visits.py       访问日志与服务器负载
    static/         样式与脚本
  db.py             数据存储
  models.py         数据模型
  creditparse.py    制作人员粘贴解析
  trackparse.py     曲目粘贴解析
  infobox.py        infobox 文本生成与解析
  config.py         配置
tests/              测试
config/             配置样例
```

---

## 编辑约定

- **详情页**右上角「编辑这张专辑 / 修改记录」与左侧「新建专辑」同排同尺寸。
- **新建页**与编辑页是同一套卡片；建好之后直接落到详情页。
- **曲目 / 制作人员**粘贴按钮只在前端填表，不提交；点「保存」才写库。
- **草稿**存在浏览器 `localStorage`，提交后不删，落到详情页才清。
- **图片**单张上限 8MB，超过 1.2MB 先在浏览器里压成 JPEG。
- **人名**一律换行分隔。人名本身可能带顿号（`むすんで、ひらいて`）、
  斜杠（`BlackY's BEATFLOOR Luminaria`）、逗号（`Riku, Clion`），
  所以不能用这些字符当分隔符。
- **词条里的人**与**这张碟的艺人**是两回事：编辑页上方的标签只是给人看的汇总，
  隐藏域里只放专辑自己声明的艺人。
- **外链名**按域名自动识别，可以改写。

---

## 许可

见 [LICENSE](LICENSE)。
