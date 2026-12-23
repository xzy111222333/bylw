# 云端部署

访问地址 http://124.221.182.25:8282/ 。应用目录 `/opt/jiaoyantai`，数据库 `/opt/jiaoyantai/prototype/data/research.db`。

Nginx仅为本应用监听8282，转发API到127.0.0.1:8283。Gunicorn由`jiaoyantai.service`管理，单进程8线程，避免进程内实验任务锁失效。原有80/443容器不变。服务与Nginx已开机自启。

`sudo systemctl restart jiaoyantai` 重启后端，`sudo journalctl -u jiaoyantai -n 100 --no-pager` 查看日志，`sudo nginx -t` 验证代理配置。前端构建必须使用 `VITE_API_BASE=/api npm run build`。

API密钥在服务器 `/opt/jiaoyantai/service.env`，权限0600，不在前端构建中。Linux语义环境位于`prototype/data/semantic/.venv`，topics-env指向同一环境，CPU PyTorch 2.5.1、sentence-transformers 3.4.1、SetFit 1.1.1、BERTopic 0.17.3。迁移使用SQLite backup快照，历史数据与分类v1.0一并保存。

已验证公网登录、651条评语/173名学生/4条异常、真实GPT-6.3 Astra抽取、BGE本地推理、30项定向后端测试与数据库quick_check。未重新运行全量九路线实验。当前为HTTP，未配置域名与HTTPS。应用保留本地教师账户，新注册账户有独立数据空间。公网API增加登录校验。
