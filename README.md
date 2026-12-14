# Desk-GS-Shadows：从影子反推灯光的可重排桌面高斯场景（研究进行中）

[English README](README_EN.md) | [日本語 README](README_JA.md)

> **English summary.** Ongoing research (started December 2026) on *re-arrangeable* tabletop scenes in 3D Gaussian
> Splatting with physically consistent shadows. The capture is cheap and structured: the **empty desk** is recorded once,
> then **one object is added per capture**. The empty desk gives a clean denominator, so the shadow of every added object
> can be measured directly as a brightness ratio. From these measured shadows we recover the **room's near lights as a
> few 3-D area lights** (position, size, orientation, colour) plus an ambient term, and use them to render the same
> objects in **arrangements that were never captured**, with their shadows.
> In a Blender mirror of the protocol (one session so far) the desk lamp is located to **2 cm**, and on three held-out
> arrangements the shadow region reaches **34.1 dB** against 19.1 dB without shadows and 34.6 dB with the true shadow
> map. On the public example of ComGS (SynCom attic scene, lights fitted from two objects, a third object held out) the
> shadow region scores 27.3 / 28.0 / 21.3 dB (second version of the fit, shadows only) against 22.0 / 20.9 / 20.2 dB
> for the better of the two ComGS variants; the third case stays weak because its two fitting objects are in line with
> the lamp (light still 0.26 scene units off). Fitted from all three objects, the light lands 0.08 from the lamp
> (first version 0.34). The lamp's place is never an input, only the answer key. The first version of the fit scored 27.4 / 26.0 / 20.0 dB; the feature and policy
> tests below were run with it. The inputs
> differ: ComGS sees only the empty scene, we also use the two extra captures. Measured with DINOv2 features on whole
> pictures the gain is small (distance to the true picture 122.9 without shadows, 123.4 ComGS traced, 117.4 ours, 114.3
> with the true shadow map): shadows cover a small part of the picture. With an open robot policy (OpenVLA) the action
> output moves about 21 % closer to its output on the true picture when the shadow is right; ours closes about 95 % of
> that gap, ComGS 56-75 %, and the margin between the two is small (ours closer in 56-64 % of the views). No robot is in
> the pictures and no task is executed.
> This page records the state of the work, including what does not work yet. The capture / benchmark code is here;
> the reconstruction and light-fitting code will be released with the paper.

![held-out arrangement](assets/compare_heldout.gif)

*一个从未拍摄过的摆法（6 个物体）。左：把物体直接摆到新位置，没有影子。中：本方法，用从影子反推出的灯生成影子。
右：真值（Blender 渲染）。完整视频：[assets/compare_heldout.mp4](assets/compare_heldout.mp4)。
Left: objects simply placed, no shadows. Middle: ours, shadows from the recovered lights. Right: ground truth.*

**状态（2026-12-12）**：虚拟测试跑通了一个场景；在 ComGS 公开的例子上做了三个物体的轮换验证（两版拟合）；真实拍摄尚未开始；论文未写。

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

- **只有一个虚拟场景和一个公开的合成场景，没有真实照片。** 这是最大的缺口。
- **灯的位置在物体与灯共线时定不准**（见下面阁楼场景的水壶一例；第二版拟合把偏差从 0.38 降到 0.26，没有消除）。
- **物体本身是弱项**：物体在拍摄位置是 28 dB，换位置后只有 19 dB（烘焙进去的明暗没有被正确重打光，表面有斑块）。
  这一部分准备改用已有的可重打光物体重建方法（[ComGS](https://github.com/NJU-3DV/ComGS)），本项目只保留"从影子反推灯"。
- **影子外的桌面掉了约 5 dB**（43.5 → 38.6）：灯光模型在本该不变的地方也改了约百分之一的亮度。
- 新位置用的是已知位姿，没有测从照片估计位姿。
- 只处理了落在桌面上的影子，没有处理物体落在物体上的影子。
- 空桌的 42.7 dB 重建用了"整个房间内部是空的"这个条件；只清理相机圈以内是 37.2 dB。
- 试过没用的：把物体做成实心体素再投影（影子图误差 0.116 → 0.175）；给物体内部填不透明高斯（分数不变，有色斑）。

## 在 ComGS 公开的例子上（SynCom 阁楼场景，2026-12-12）

[ComGS](https://github.com/NJU-3DV/ComGS)（NJU-3DV，ICLR 2026）的合成数据集 SynCom 里，同一个阁楼场景分别单独摆过瓶子、水壶、马，
位置各不相同，并给出了真值图。这正好是本项目采集流程的缩小版：没有物体的场景是"空桌"，每个物体的一组照片是一次"加一个物体"。

做法：每次用**两个物体的影子**反推灯，预测**第三个物体**的影子，和它的 72 张真值图比；三个物体轮流当测试对象，
测试物体的照片不参加拟合。场景和物体的高斯、物体本身的重打光都直接用 ComGS 的结果，只把桌面上的影子换成本方法的。
ComGS 按作者脚本里这几个例子的设置运行（作者提供的灯光图，探针版和光线追踪版各一次）。

![attic bottle](assets/attic_bottle.jpg)

*测试对象是瓶子（灯由水壶和马的影子反推）。四栏的视频：[assets/attic_bottle.mp4](assets/attic_bottle.mp4)（没有影子 | ComGS | 本方法 | 真值）。*

桌面影子区 PSNR / dB（**第一版拟合**；上面的图和视频、下一节对 DINOv2 和 OpenVLA 的测试都是这一版。第二版见本节末尾）：

| 测试对象 | 没有影子 | ComGS（探针） | ComGS（光线追踪） | 反推的面光源 | 上限：真实的影子图 | 反推的灯离可见的油灯 |
|---|---|---|---|---|---|---|
| 马 | 16.5 | 20.6 | 22.0 | **27.4** | 27.6 | 0.03 |
| 瓶子 | 15.8 | 18.6 | 20.9 | **26.0** | 29.5 | 0.04 |
| 水壶 | 13.6 | **20.2** | 18.6 | 20.0 | 24.3 | 0.38 |

整张图的 PSNR 三例平均：本方法 26.4，ComGS 光线追踪 26.0，ComGS 探针 25.7（影子只占画面的一小块）。
距离的单位是场景单位；作为参照，三个物体高 0.27–0.39。

![attic shadow maps](assets/attic_shadow_maps.jpg)

*从正上方看的影子（桌面亮度 ÷ 没有物体的场景）。每行一个测试对象；最后一列是从真值图测出的影子。
Shadows seen from above, one held-out object per row; last column measured from the ground-truth pictures.*

读这张表要注意：

- **输入不一样。** ComGS 只看没有物体的场景，灯光是扩散模型补出来的环境光图；本方法多用了两组放了别的物体的照片。
  这是本方法的前提，不是同等条件下的比较。
- **水壶一例没有更好。** 用来反推的瓶子和马，与油灯几乎在一条直线上（从灯看过去方向只差 0.1°），灯沿这条线的远近定不下来，
  反推的灯偏了 0.38，预测的影子方向明显歪了（上图第三行）。这个原因后来用 7 种物体组合验证了（见下面"当天晚些时候的改进"）。
  对采集的含义：物体从灯的方向看要散开。
- 只处理落在桌面这一个平面上的影子；ComGS 能给任意表面加影子。
- 一个场景、三个物体。
- SynCom 的 PNG 是压过高光的色调，不是普通 sRGB。这里先从数据集的线性 EXR 和 PNG 的对应关系学出色调曲线
  （平均误差 0.3–0.6 %），还原成线性光之后再求"真值 ÷ 没有物体的场景"。
- "可见的油灯位置"是从真值图里过曝像素对应的表面点估计的，不是数据集的标注。
- 所有分数都是本项目自己算的，不是 ComGS 论文里的数字。

### 当天晚些时候的改进：偏差从哪里来（2026-12-12）

**共线的说法用物体组合验证了。** 用第一版拟合，从 1 个、2 个、3 个物体的全部 7 种组合各反推一次灯：

| 用来反推的物体 | 从反推出的灯看，物体散开的角度 | 灯离可见的油灯 |
|---|---|---|
| 瓶子 | 0° | 4.14 |
| 水壶 | 0° | 0.65 |
| 马 | 0° | 3.48 |
| 瓶子 + 马 | 0° | 0.38 |
| 瓶子 + 水壶 | 43° | 0.03 |
| 水壶 + 马 | 38° | 0.07 |
| 三个一起 | 31° | 0.34 |

散开 0° 的四组都定不准，散开约 40° 的两组定到 0.03–0.07。这个角度不需要知道真实的灯在哪，可以当报警用。
但三个物体一起时它没有报警，灯却偏了 0.34：除了几何，拟合本身还有偏差。

**偏差的一个来源：没有物体的场景那张图自己的误差。** 桌面上有几块反光，真值图里有，高斯重建的空场景里没有，
"真值 ÷ 空场景"在这些地方凭空多出一块，而且每组照片里都在同一个位置。它们占了拟合误差的大头
（消掉之后误差从 0.0086 降到 0.0018），灯放在不同位置造成的差别被淹没在里面。

**第二版拟合**改了三处：

1. 各组照片**互相比**：每个桌面格子先减去各组照片的平均，所有照片共有的误差就抵消了。
2. 每盏灯从 3 个起点各搜索一遍，取最好的。
3. 搜索时可以沿"灯到物体"的连线直接前后移动。

只做第 1 条不够：单独用它时搜索卡在半路，两例反而变差（瓶子 23.4，水壶 19.0）。

两版都只用影子找灯。画面里那盏看得见的油灯的位置不参加计算，只当答案用来量误差。

桌面影子区 PSNR / dB：

| 测试对象 | ComGS（探针） | ComGS（光线追踪） | 第一版 | **第二版** | 上限：真实的影子图 |
|---|---|---|---|---|---|
| 马 | 20.6 | 22.0 | 27.4 | **27.3** | 27.6 |
| 瓶子 | 18.6 | 20.9 | 26.0 | **28.0** | 29.5 |
| 水壶 | 20.2 | 18.6 | 20.0 | **21.3** | 24.3 |

整张图的 PSNR 三例平均：第一版 26.4，第二版 26.5。

反推出的灯离可见的油灯（场景单位，物体高 0.27–0.39）：

| 用来反推的物体 | 第一版 | 第二版 |
|---|---|---|
| 瓶子 + 水壶（测试对象是马） | 0.03 | 0.05 |
| 水壶 + 马（测试对象是瓶子） | 0.04 | 0.01 |
| 瓶子 + 马，与灯共线（测试对象是水壶） | 0.38 | 0.26 |
| 三个一起 | 0.34 | **0.08** |

三个物体一起用时的偏差从 0.34 降到 0.08；共线的那一对只从 0.38 降到 0.26。

![attic shadow maps, versions](assets/attic_shadow_maps_v2.jpg)

*从正上方看的影子，每行一个测试对象（马、瓶子、水壶）。水壶一行：第一版的影子方向歪了，第二版歪得少一些，仍然没有对上真值。
Shadows seen from above; rows: horse, bottle, kettle held out.*

这一小节的限制：

- **水壶在第二版里只比 ComGS 探针版高 1.1 dB**，灯仍偏 0.26。搜索停下的位置和真实位置的拟合误差只差 1 %
  （0.00181 对 0.00183），两个共线的物体分不出这两个位置。
- 第二版要求至少两组照片（要互相比），只有一个物体时用不了。
- 第二版没有在上面的虚拟桌面场景上重跑；7 种组合的表是第一版的，第二版只跑了其中 4 种（三对和三个一起）。
- 下一节对 DINOv2 和 OpenVLA 的测试用的是第一版的画面，没有重跑。
- 试过没用的：靠拟合误差判断灯有没有定准（共线的一对反而显得比定得准的两对更确定）；把灯改成竖直的灯管；
  让物体也挡住来自半球的环境光。
- 仍然是一个场景、三个物体。

### 影子对不对，机器人用的模型在乎吗（2026-12-12）

同一批画面（三个测试对象 × 72 个视角），每个视角的各种画面只有影子不同，其余完全一样。
用 DINOv2（base，很多机器人策略的视觉骨干）提取特征，量它和真值图特征的距离（1 − 余弦相似度，× 1000，按图块平均；越小越接近真值）：

| 画面 | 距离（216 个视角的平均） | 95 % 区间 |
|---|---|---|
| 没有影子 | 122.9 | 118.6–127.5 |
| ComGS（探针） | 124.5 | 120.1–129.1 |
| ComGS（光线追踪） | 123.4 | 119.1–127.9 |
| 顶棚网格灯 | 119.5 | 115.1–124.3 |
| **反推的面光源** | **117.4** | 113.0–122.2 |
| 上限：真实的影子图 | 114.3 | 110.0–119.1 |

逐视角配对：本方法比 ComGS 光线追踪近 6.0（区间 5.2–6.8），90 % 的视角里更接近真值；比"没有影子"近 5.5，88 % 的视角里更接近。

**结论：这是小改进。** 影子只占画面的一小块：影子区域里的画面质量差距很大（见上表，约 4 dB），
但摊到整张图的特征上，从"没有影子"到"影子完全正确"一共只差 8.6（约 7 %），本方法拿回其中约 64 %。
其余的距离来自高斯重建本身与真值图的差别，与影子无关。所以目前能说的是"影子区域明显更准，整张图的指标小幅提升"，
不能说"显著提高了机器人感知的真实度"。

**再用一个机器人策略模型量一次**（OpenVLA 7B，4 位量化；看一张图加一句指令，输出 7 维动作）。
基准是它看真值图时输出的动作，量它看每种画面时输出的动作偏离多少（各维期望动作之差的平均，归一化单位 × 1000；
两句指令"pick up the …""move the … to the right side of the table"的平均；216 个视角）。画面分别按整幅 16:9 和裁出中间 4:3 两种方式送入：

| 画面 | 整幅画面 | 95 % 区间 | 裁成 4:3 | 95 % 区间 |
|---|---|---|---|---|
| 没有影子 | 187.3 | 175.7–198.4 | 191.4 | 179.6–203.3 |
| ComGS（探针） | 157.8 | 148.4–167.2 | 159.2 | 150.7–168.1 |
| ComGS（光线追踪） | 158.1 | 148.9–167.6 | 167.4 | 157.8–177.5 |
| 顶棚网格灯 | 158.5 | 148.1–168.9 | 162.5 | 152.8–171.9 |
| **反推的面光源** | **148.9** | 139.8–158.3 | **150.7** | 142.3–159.7 |
| 上限：真实的影子图 | 147.6 | 138.7–156.4 | 148.7 | 140.5–157.1 |
| 参照：相机挪到相邻视角 | 274.1 | 261.7–286.5 | 280.5 | 268.7–292.1 |

逐视角配对（负数 = 本方法更接近真值）：对 ComGS 光线追踪 −9.2（区间 −15.6…−2.9）和 −16.7（−24.0…−9.1）；
对 ComGS 探针 −8.9（−13.7…−3.8）和 −8.5（−14.3…−2.9）；本方法更接近真值的视角占 56–64 %。

**能说的：**

- **有没有影子，策略在乎。** 从"没有影子"到"影子完全正确"，动作偏差降了约 21–22 %（两种送入方式下区间都不含零）。
- **本方法基本到了上限**：补回了这段差距的约 95 %；ComGS 补回 56–75 %。
- **本方法对 ComGS 的优势是小的。** 平均值上两种送入方式都成立，但只在略多于一半的视角里更接近真值；
  分物体看，整幅画面时马和瓶子两例与 ComGS 光线追踪没有差别（167 对 170，152 对 152），裁成 4:3 时三例都更接近。
  所以结论是"策略明显在乎有没有一个大致正确的影子，对影子准到什么程度只是略微在乎"。

**不能说的，和这个测试的硬伤：**

- 画面里没有机械臂，也不执行任务：量的是策略输出被带偏多少，不是任务成功率。个别视角上模型输出的动作很极端，说明这些画面偏离它的训练数据。
- 即使影子完全正确，偏差仍有约 148，超过相邻视角差距的一半：大头来自高斯重建与真值图的其他差别。
- 一个模型、一个场景、三个物体。
- 模型自己逐步生成的动作与本测试一次前向得到的动作，在 864 次里有 28 次不一致（数值上的近似平局）。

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
