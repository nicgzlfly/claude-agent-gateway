# 推文捕获

当用户粘贴推文内容、推文 URL、或说"保存推文"时触发。

## 步骤
1. 如果是 URL → 使用 WebFetch 抓取内容；如果是文字 → 直接解析
2. 提取：作者、核心观点、涉及标的
3. 区分类型：
   - "机会信号" → 某个标的可能有交易机会（提醒用户用自己的体系判断进出场）
   - "知识/观点" → 宏观分析、市场洞察、交易理念
4. 追加到 insights/tweets/by-date/{today}.md
5. 同时追加到 insights/tweets/by-topic/{topic}.md
6. 如果与 thesis/active/ 中的论点相关，标注关联
