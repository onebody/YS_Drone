---
name: threejs-viewmode-debug
description: 排查与修复本项目 Three.js 模拟器的视角切换、第一视角云台、键盘/拖拽控制失效类问题，含真实按键监视器与输入-状态-输出三段定位流程。Use when 用户反馈 第一视角云台失效、视角切不过去、按键或拖动无反应、画面冻结 等针对 simulator.html 等 Three.js 画布页面的症状
---

# Three.js 视角/云台控制失效排查

针对本仓库 `frontend/student/simulator.html`（Three.js r149 全局版、单文件、无构建）及其他同构 Three.js 画布页面。核心教训：**"控制失效"多数不是渲染代码坏了，而是档位/输入路径/浏览器节流三者之一**。禁止一上来改 UI 显隐或重写控制逻辑。

## 排查总流程（三段定位）

按 数据流 逐段验证，每段先取证再下结论：

1. **输入层** — 真实按键能否写入 `keys[code]` 表
2. **状态层** — 主循环是否每帧读取输入并更新相机状态（`gimbalPitch/gimbalYaw` 等）
3. **输出层** — 状态是否反映到 `camera.rotation/position` 并渲染

## 第一步：装真实按键监视器（必做，勿跳过）

用户说"失效"时先取证用户**真实**按了什么。用 `run_mcp(server_name="integrated_code_mode", tool_name="Exec")` 调 `await tools.external_browser_evaluate({script, tabId})` 注入：

```js
(function(){
  if(window.__mon) return 'already';
  window.__mon={key:[],pitch:[],frames:0,vis:[],focus:[]};
  window.addEventListener('keydown',function(e){window.__mon.key.push(Date.now()%100000+' d:'+e.code+' rep='+e.repeat);},true);
  window.addEventListener('keyup',function(e){window.__mon.key.push(Date.now()%100000+' u:'+e.code);},true);
  document.addEventListener('visibilitychange',function(){window.__mon.vis.push(Date.now()%100000+' '+document.visibilityState);});
  window.addEventListener('blur',function(){window.__mon.focus.push('blur');});
  window.addEventListener('focus',function(){window.__mon.focus.push('focus');});
  setInterval(function(){ try{ window.__mon.pitch.push('m='+r3.camMode+' p='+r3.gimbalPitch.toFixed(2)+' K='+(!!keys['KeyK'])); }catch(e){} },250);
  (function fc(){ window.__mon.frames++; requestAnimationFrame(fc); })();
  return 'installed';
})()
```

然后请用户真实操作一轮（可用 `browser_waiting_for_user_interaction`），回收 `JSON.stringify(window.__mon)` 读数。

**本次实战教训**：用户按了 7 次 C 停在「操控手档」（camMode=2，相机自动追踪、不接受手动云台），随后按的是方向键而非 IJKL——"云台失效"实为**档位错误**。读数里 `m=2` 直接暴露根因。

## 已知根因清单（按命中率排序）

| 症状 | 根因 | 处置 |
|---|---|---|
| 云台/按键全无反应 | 停错档位（如操控手档），四档循环 C 键难以辨认 | 徽标 + 数字键 1-4 直选 + 切换大字闪现（见下） |
| 自动化测试全过、用户真按无效 | `dispatchEvent` 绕过焦点/快捷键层；浏览器自有快捷键或中文输入法吞键 | 用监视器取证真实 `e.code`；提示用户切英文输入法 |
| 代码正确但状态不积分 | 后台标签 rAF 被浏览器暂停（`visibilityState='hidden'`） | 非 bug。真实使用时窗口置前；测试时 `document.hasFocus()` 先检查 |
| 某类键无效其余正常 | `e.code` 值差异（CDP 注入发 `Key4`，真实键盘是 `Digit4`） | 正则同时兼容 `/^(?:Digit\|Key)([1-4])$/` |
| 切模式后整组失效 | 模式切换函数遗漏重置（残留 drag/keys/fov） | 切换入口统一收口 `setCamMode()`，进出各档显式重置 |
| 切回前台画面猛跳 | 大 dt 一次积分 | 主循环 `dt=Math.min((ts-lastFrame)/1000, 0.05)` |

## 防错档三件套（修复模式，已落地于 simulator.html，勿回退）

1. **左上角常驻徽标** `#cam-badge`：显示`【N/4】档名`，FPV 档红色高亮（`.cam-badge.fpv`）
2. **数字键 1-4 直选**：`setCamMode(m)` 统一入口（FOV 切换、云台回中、提示更新、闪现全在里面）；`cycleCamMode()` 只是 `(m+1)%4` 的包装
3. **切换闪现** `#cam-flash`：中央大字 1.3s 动画，`classList.remove('show'); void offsetWidth; add('show')` 重启动画

## 拖拽转云台绑定模式（鼠标+触屏统一）

关键结构：**mousedown 绑在 wrap、mousemove/mouseup 绑在 window**（拖出画布不丢）；触屏用 `identifier` 跟踪多指；灵敏度约 0.0045 rad/px；仅 FPV 档生效；触屏起点若 `closest('.touch-pad')` 在底部虚拟按键区则忽略。完整实现见 simulator.html 的 `bindGimbalDrag(wrap)` 与 `nudgeGimbal(dp,dy)`（限幅收口一处，键盘 IJKL 与拖拽共用）。

## 测试验证注意事项（本项目惯例，踩过的坑）

- **后台标签一切定时器被节流**：rAF 停 → `elapsed` 不涨、积分失效。测试前 `activate` 标签并确认 `document.visibilityState==='visible'`；hidden 下验证逻辑可手动逐帧调 `renderRoute3D(0.016)`（与主循环同函数）
- **模拟"按住"**：CDP `press_key` 是瞬时点按（keydown 立即 keyup）。注入钩子拦 keyup：`window.addEventListener('keyup', e=>{if(e.code==='KeyK') e.stopImmediatePropagation();}, true)`，再 press_key
- **验证相机输出**：读 `r3.camera.rotation.x/y`（YXZ 序，pitch 正=抬头）而非只读 gimbal 状态
- **摆机位脚本**：`mission.scene.wind={x:0,y:0}; drone.x=400; drone.y=460; drone.alt=30; drone.yaw=0; r3.camMode=N`（mission 2 有东风，不清零飞机会漂）
- **训练限时 240s**：到点弹结束遮罩停 rAF；长测试先刷新
- **语法校验**：python 正则提取 `<script>` 到 /tmp 后 `node --check`
- **截图**：`external_browser_take_screenshot({tabId})`，用 Read 看图，禁止凭空描述画面
- 全局变量可用：`drone, keys, stats, r3, mission, contactState`；障碍物无全局变量，用 `mission.scene.obstacles`
