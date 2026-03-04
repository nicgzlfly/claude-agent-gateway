# 机会扫描

当用户说"机会扫描"/"scan"/"有什么机会"时触发。

## 步骤
1. 读取最近 7 天 insights/tweets/ 中标记为"机会信号"的内容
2. 读取 watchlist/ 中的关注标的
3. 对比 thesis/active/ 中的活跃论点
4. 输出：可能的交易机会列表，标注来源
5. 提醒：这些是机会信号，进出场请参考 strategies/my-system.md
