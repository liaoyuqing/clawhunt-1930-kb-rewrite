# PR #2 头与 main 的对应关系

交付时仓库 main 与 PR #2 头为同一棵树，逐 blob 无差异文件。

- 比对：`git rev-parse main^{tree}` 与 `git rev-parse <pr-head>^{tree}` 相等；逐文件匿名取回比对见 `docs/checks/anon-access.log`。
- 提交 sha 随每次推送变化，本文件不固定具体数值。
