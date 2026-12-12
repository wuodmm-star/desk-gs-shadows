# Desk-GS-Shadows：从影子反推灯光的可重排桌面高斯场景（研究进行中）

> **English summary.** Ongoing research (started December 2026) on *re-arrangeable* tabletop scenes in 3D Gaussian
> Splatting with physically consistent shadows. The capture is cheap and structured: the **empty desk** is recorded once,
> then **one object is added per capture**. The empty desk gives a clean denominator, so the shadow of every added object
> can be measured directly as a brightness ratio. From these measured shadows we recover the **room's near lights as a
> few 3-D area lights** (position, size, orientation, colour) plus an ambient term, and use them to render the same
> objects in **arrangements that were never captured**, with their shadows.
> In a Blender mirror of the protocol (one session so far) the desk lamp is located to **2 cm**, and on three held-out
> arrangements the shadow region reaches **34.1 dB** against 19.1 dB without shadows and 34.6 dB with the true shadow
> map. This page records the state of the work, including what does not work yet. The capture / benchmark code is here;
> the reconstruction and light-fitting code will be released with the paper.

![held-out arrangement](assets/compare_heldout.gif)

*一个从未拍摄过的摆法（6 个物体）。左：把物体直接摆到新位置，没有影子。中：本方法，用从影子反推出的灯生成影子。
右：真值（Blender 渲染）。完整视频：[assets/compare_heldout.mp4](assets/compare_heldout.mp4)。
Left: objects simply placed, no shadows. Middle: ours, shadows from the recovered lights. Right: ground truth.*

**状态（2026-12-12）**：虚拟测试跑通了一个场景；真实拍摄尚未开始；论文未写。下面的数字都只来自这一个虚拟场景。

## 研究的问题

机器人桌面操作需要大量"同一张桌子、不同摆法"的图像。把物体的高斯直接搬到新位置很容易，但影子不会跟着走：
旧影子留在原地，新位置没有影子。现有的高斯场景合成方法大多把灯光当成无穷远的环境光图（有的由扩散模型猜出），
对室内近处的灯（台灯、顶灯）给不出位置，所以影子的方向和软硬会随位置出错。

本项目的想法：

1. **采集流程**：空桌拍一圈 → 每次加一个物体再拍一圈。物体只需要这一次采集就进入"物体库"。
2. **影子是测出来的**：有了空桌，"加了物体的桌面 ÷ 空桌"就是影子本身，桌面纹理被除掉了。
3. **从影子反推灯**：用少量三维面光源（位置、大小、朝向、颜色）加一个环境光项去解释所有测到的影子，
   遮挡物就是物体自己的高斯。
4. **合成新摆法**：物体放到新位置，用反推出的灯重新算影子，乘回空桌。
5. **在没见过的摆法上对答案**：评测用的摆法不参加任何一步拟合。

## 虚拟测试

为了让每个答案都已知（灯在哪、每种摆法的真实画面），先在 Blender 里把采集流程照搬了一遍：

![capture protocol](assets/capture_protocol.jpg)

*一次虚拟采集。每行一次拍摄：空桌、逐个加入 6 个物体、3 个只用来对答案的新摆法。
列：一个测试视角 / 物体遮罩 / 俯视图 / 桌面亮度 ÷ 空桌（真实的影子）。
Rows: empty desk, six add-one captures, three held-out arrangements. Columns: a test view, object masks, top view,
desk brightness relative to the empty desk (the true shadows).*

场景：1 米见方的木纹桌面，一个封闭房间，一块顶灯 + 一盏斜着照的小台灯；每次采集 80 张训练视角 + 20 张测试视角，512 像素。

### 结果（1 个场景，3 个没见过的摆法，每个 20 个视角，PSNR / dB）

| 方法 | 影子区 | 影子外的桌面 | 物体本身 |
|---|---|---|---|
| 直接摆放（没有影子） | 19.1 | 43.5 | 16.7 |
| 顶棚网格灯（本项目早期的灯光模型） | 29.3 | 38.4 | 16.7 |
| **反推的三维面光源** | **34.1** | 38.6 | 19.2 |
| 直接给真实的灯（参考） | 35.1 | 38.6 | 19.2 |
| 上限：真实的影子图（参考） | 34.6 | 45.9 | 16.9 |

反推出的灯和真实的灯：

| 灯 | 位置误差 | 大小（等面积半径） | 朝向误差 |
|---|---|---|---|
| 台灯 | 2 cm | 9 cm（真实 8 cm） | 0.9° |
| 顶灯 | 11 cm | 31 cm（真实 30 cm） | 1.3° |

顶灯被拆成了两盏（另一盏离真实位置 22 cm，占 14 % 的强度）。

![move](assets/move_object.gif)

*一个物体绕桌面移动，影子随位置变化（[视频](assets/move_object.mp4)）。*

### 目前不行的地方

- **只有一个虚拟场景，没有真实照片。** 这是最大的缺口。
- **物体本身是弱项**：物体在拍摄位置是 28 dB，换位置后只有 19 dB（烘焙进去的明暗没有被正确重打光，表面有斑块）。
  这一部分准备改用已有的可重打光物体重建方法（[ComGS](https://github.com/NJU-3DV/ComGS)），本项目只保留"从影子反推灯"。
- **影子外的桌面掉了约 5 dB**（43.5 → 38.6）：灯光模型在本该不变的地方也改了约百分之一的亮度。
- 新位置用的是已知位姿，没有测从照片估计位姿。
- 只处理了落在桌面上的影子，没有处理物体落在物体上的影子。
- 空桌的 42.7 dB 重建用了"整个房间内部是空的"这个条件；只清理相机圈以内是 37.2 dB。
- 试过没用的：把物体做成实心体素再投影（影子图误差 0.116 → 0.175）；给物体内部填不透明高斯（分数不变，有色斑）。

## 此前在真实照片上的结果（删除物体，早期的灯光模型）

公开数据 3DGS-CD（真实桌面，物体被拿走前后各拍一组），把物体和它的影子一起删掉，和真实的"拿走后"照片比，
原影子区域的 PSNR：

| 传统 2D 修补 | LaMa | 只删物体 | OSOR | RORem | ObjectClear | 本项目 |
|---|---|---|---|---|---|---|
| 20.3 | 21.5 | 21.9 | 22.1 | 22.3 | 23.4 | **24.4** |

三个场景的平均。每个场景只有 4 张可评分的照片，三个场景是同一张桌子，1 dB 以内的差距不能算数；
物体原来站的那块桌面仍看得出补丁。

## 代码

`capture/` 是虚拟采集（也就是这个测试的基准数据生成器），需要 Blender（在 5.3 上测试）：

```shell
blender --background --factory-startup --python capture/blender_capture.py -- <输出目录> <种子> \
        --res 512 --objects 6 --tests 3 --train 80 --test 20 --samples 128
python capture/cap_preview.py <输出目录>/cap_<种子>        # 预览图
```

输出：`meta.json`（真实的灯、物体库、每次采集的位姿）和每次采集一个 `.npz`（线性图像、物体遮罩、相机、俯视真值）。
RTX 4060 笔记本上一个场景约 30 分钟。

重建、反推灯、合成和评分的代码随论文一起公开。

## 相关工作

Sato, Sato, Ikeuchi "Illumination from Shadows"（2003）；Jiddi 等（2018，用深度相机从影子的亮度比求点光源位置）；
Swedish 等 "Objects as Cameras"（ICCV 2021）；ComGS（ICLR 2026）；GauComp（CGF 2026）；LightHarmony3D；GraftRay；
AEGIR；LightFuse；CObL；3DGS-CD（数据集）；Remove360（数据集）。
截至 2026-12-12 的检索中，没有找到"空桌做分母 + 三维面光源 + 在未拍摄的摆法上验证"的完整做法；如果有遗漏，欢迎在 Issues 里指出。

## 联系

GitHub Issues，或 [@wuodmm-star](https://github.com/wuodmm-star)。
