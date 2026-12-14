🌐 [中文](README.md) | [日本語](README_JA.md) | **English**

# Desk-GS-Shadows: re-arrangeable tabletop Gaussian scenes with lights recovered from shadows (research in progress)


Ongoing research (started December 2026) on *re-arrangeable* tabletop scenes in 3D Gaussian Splatting with physically
consistent shadows. This page records the state of the work, including what does not work yet. The capture / benchmark
code is here; the reconstruction and light-fitting code will be released with the paper.

![held-out arrangement](assets/compare_heldout.gif)

*An arrangement that was never captured (6 objects). Left: objects simply placed at the new positions, no shadows.
Middle: ours, shadows from the lights recovered from shadows. Right: ground truth (Blender render).
Full video: [assets/compare_heldout.mp4](assets/compare_heldout.mp4).*

**Status (2026-12-12):** the virtual test runs on one scene; one leave-one-object-out test was done on the public
example of ComGS (two versions of the fit); real captures have not started; no paper is written.

## The problem

Robot tabletop manipulation needs many images of the same desk in different arrangements. Moving an object's Gaussians to
a new place is easy, but the shadow does not follow: the old shadow stays where it was and the new place has none.
Most existing composition methods for Gaussian scenes treat the lighting as an environment map at infinity (sometimes
guessed by a diffusion model). For near indoor lights (a desk lamp, a ceiling light) such a map has no position, so the
direction and softness of the shadow go wrong as the object moves.

The idea of this project:

1. **Capture protocol.** Record the empty desk once, then add one object per capture. One capture is enough for an
   object to enter the "object library".
2. **Shadows are measured.** With the empty desk available, "desk with the object ÷ empty desk" is the shadow itself;
   the desk texture cancels.
3. **Lights from shadows.** A few 3-D area lights (position, size, orientation, colour) plus one ambient term have to
   explain all measured shadows. The occluders are the objects' own Gaussians.
4. **Compose new arrangements.** Put the objects at new places, recompute the shadows with the recovered lights, and
   multiply them back onto the empty desk.
5. **Check on arrangements that were never seen.** The test arrangements take no part in any fitting step.

## Virtual test

To have every answer known (where the lights are, the true picture of every arrangement), the capture protocol was
first mirrored in Blender:

![capture protocol](assets/capture_protocol.jpg)

*One virtual session. One row per capture: the empty desk, six add-one captures, three held-out arrangements used only
for checking. Columns: a test view / object masks / top view / desk brightness ÷ empty desk (the true shadows).*

Scene: a 1 m square wood-grain desk in a closed room, one ceiling panel plus one small desk lamp shining at an angle;
80 training views and 20 test views per capture, 512 pixels.

### Results (1 scene, 3 held-out arrangements, 20 views each, PSNR / dB)

| Method | Shadow region | Desk outside the shadows | Objects |
|---|---|---|---|
| Objects simply placed (no shadows) | 19.1 | 43.5 | 16.7 |
| Ceiling grid of lights (this project's earlier light model) | 29.3 | 38.4 | 16.7 |
| **Recovered 3-D area lights** | **34.1** | 38.6 | 19.2 |
| The true lights given directly (reference) | 35.1 | 38.6 | 19.2 |
| Upper bound: the true shadow map (reference) | 34.6 | 45.9 | 16.9 |

Recovered lights against the true ones:

| Light | Position error | Size (radius of equal area) | Orientation error |
|---|---|---|---|
| Desk lamp | 2 cm | 9 cm (true 8 cm) | 0.9° |
| Ceiling light | 11 cm | 31 cm (true 30 cm) | 1.3° |

The ceiling light was split into two (the second one is 22 cm from the true position and carries 14 % of the strength).

![move](assets/move_object.gif)

*One object moved around the desk; the shadow changes with the position ([video](assets/move_object.mp4)).*

### What does not work yet

- **Only one virtual scene and one public synthetic scene, no real photos.** This is the largest gap.
- **The light position is not pinned down when the objects are in line with the light** (see the kettle case in the
  attic scene below; the second version of the fit reduces the offset from 0.38 to 0.26 and does not remove it).
- **The objects themselves are the weak part.** An object scores 28 dB where it was captured and only 19 dB after it is
  moved (the baked-in shading is not relit correctly, the surfaces are blotchy). This part is planned to be replaced by
  an existing relightable object reconstruction ([ComGS](https://github.com/NJU-3DV/ComGS)); this project keeps only
  "lights from shadows".
- **The desk outside the shadows loses about 5 dB** (43.5 → 38.6): the light model changes the brightness by about one
  percent where nothing should change.
- New positions use known poses; estimating the pose from photos was not tested.
- Only shadows that fall on the desk are handled, not shadows of objects on other objects.
- The 42.7 dB reconstruction of the empty desk uses the condition "the whole inside of the room is empty"; cleaning
  only inside the camera ring gives 37.2 dB.
- Tried without success: turning objects into solid voxels before projecting them (shadow-map error 0.116 → 0.175);
  filling the inside of objects with opaque Gaussians (same score, colour blotches).

## On the public example of ComGS (SynCom attic scene, 2026-12-12)

In SynCom, the synthetic data set of [ComGS](https://github.com/NJU-3DV/ComGS) (NJU-3DV, ICLR 2026), the same attic
scene has a bottle, a kettle and a horse placed in it one at a time, at different places, each with ground-truth
pictures. This is a small version of our capture protocol: the scene without an object is the "empty desk", and each
object's picture set is one "add one object" capture.

Procedure: the lights are fitted from **the shadows of two objects** and used to predict the shadow of **the third
object**, which is compared with its 72 ground-truth pictures. Each of the three objects is held out in turn; the
pictures of the held-out object take no part in the fit. The Gaussians of the scene and of the objects, and the
relighting of the object itself, are taken from ComGS unchanged; only the shadow on the table is replaced by ours.
ComGS was run with the settings of the authors' script for these cases (the authors' light maps, once with probes and
once with traced shadows).

![attic bottle](assets/attic_bottle.jpg)

*Held-out object: the bottle (lights fitted from the shadows of the kettle and the horse). Four-panel video:
[assets/attic_bottle.mp4](assets/attic_bottle.mp4) (no shadow | ComGS | ours | ground truth).*

PSNR of the shadow region on the table / dB (**first version of the fit**; the picture and video above and the
DINOv2 / OpenVLA tests in the next section use this version. The second version is at the end of this section):

| Held-out object | No shadow | ComGS (probes) | ComGS (traced) | Recovered area lights | Upper bound: true shadow map | Recovered light to the visible oil lamp |
|---|---|---|---|---|---|---|
| Horse | 16.5 | 20.6 | 22.0 | **27.4** | 27.6 | 0.03 |
| Bottle | 15.8 | 18.6 | 20.9 | **26.0** | 29.5 | 0.04 |
| Kettle | 13.6 | **20.2** | 18.6 | 20.0 | 24.3 | 0.38 |

Whole-picture PSNR, mean of the three cases: ours 26.4, ComGS traced 26.0, ComGS probes 25.7 (the shadow covers a small
part of the picture). Distances are in scene units; for scale, the three objects are 0.27–0.39 high.

![attic shadow maps](assets/attic_shadow_maps.jpg)

*Shadows seen from above (table brightness ÷ scene without the object). One held-out object per row; the last column is
the shadow measured from the ground-truth pictures.*

Things to keep in mind when reading this table:

- **The inputs differ.** ComGS sees only the scene without objects, and its lighting is an environment map completed by
  a diffusion model; our method also uses two picture sets with other objects placed in the scene. That is the premise
  of the method, not a comparison under equal conditions.
- **The kettle case is no better.** The bottle and the horse used for the fit are almost in line with the oil lamp
  (their directions seen from the lamp differ by 0.1°), so the distance of the light along that line is not determined.
  The recovered light is off by 0.38 and the predicted shadow points in a visibly wrong direction (third row above).
  This cause was later checked with the 7 combinations of objects (see "Improvements later the same day" below).
  Consequence for capturing: the objects should be spread out as seen from the light.
- Only shadows on the single table plane are handled; ComGS shades arbitrary surfaces.
- One scene, three objects.
- The SynCom PNGs are tone-mapped with compressed highlights, not plain sRGB. A tone curve is first learned from the
  data set's linear EXR / PNG pairs (mean error 0.3–0.6 %) and inverted, and "true picture ÷ scene without the object"
  is taken in linear light.
- The "position of the visible oil lamp" is estimated from the surface points of the burnt-out pixels in the
  ground-truth pictures; it is not an annotation of the data set.
- All scores were computed by this project; they are not numbers from the ComGS paper.

### Improvements later the same day: where the bias comes from (2026-12-12)

**The collinearity explanation was checked with combinations of objects.** With the first version of the fit, the
lights were recovered from each of the 7 combinations of 1, 2 and 3 objects:

| Objects used for the fit | Angle over which the objects spread, seen from the recovered light | Recovered light to the visible oil lamp |
|---|---|---|
| Bottle | 0° | 4.14 |
| Kettle | 0° | 0.65 |
| Horse | 0° | 3.48 |
| Bottle + horse | 0° | 0.38 |
| Bottle + kettle | 43° | 0.03 |
| Kettle + horse | 38° | 0.07 |
| All three | 31° | 0.34 |

The four cases with 0° spread are all off; the two cases with about 40° spread land within 0.03–0.07. The angle needs
no knowledge of the true light, so it can serve as a warning. With all three objects, however, it gives no warning and
the light is still off by 0.34: besides the geometry, the fit itself is biased.

**One source of the bias: errors of the picture of the scene without objects.** The table has a few highlights that
are in the ground-truth pictures and missing in the Gaussian reconstruction of the empty scene. "True picture ÷ empty
scene" therefore has extra patches there, at the same place in every picture set. They made up most of the fit error
(with them removed it drops from 0.0086 to 0.0018), and the differences caused by moving the light were buried in it.

**The second version of the fit** changes three things:

1. The picture sets are **compared with each other**: for every table cell the mean over the picture sets is taken
   off first, so whatever all sets share cancels.
2. Every light is searched from 3 starting places and the best result is kept.
3. The search may also move a light straight along the line from the light to the objects.

Item 1 alone is not enough: used alone, the search stops half-way and two cases get worse (bottle 23.4, kettle 19.0).

Both versions find the light from shadows only. The place of the oil lamp that is visible in the pictures takes no
part in the computation; it is only the answer key for measuring the error.

PSNR of the shadow region on the table / dB:

| Held-out object | ComGS (probes) | ComGS (traced) | First version | **Second version** | Upper bound: true shadow map |
|---|---|---|---|---|---|
| Horse | 20.6 | 22.0 | 27.4 | **27.3** | 27.6 |
| Bottle | 18.6 | 20.9 | 26.0 | **28.0** | 29.5 |
| Kettle | 20.2 | 18.6 | 20.0 | **21.3** | 24.3 |

Whole-picture PSNR, mean of the three cases: first version 26.4, second version 26.5.

Recovered light to the visible oil lamp (scene units; the objects are 0.27–0.39 high):

| Objects used for the fit | First version | Second version |
|---|---|---|
| Bottle + kettle (horse held out) | 0.03 | 0.05 |
| Kettle + horse (bottle held out) | 0.04 | 0.01 |
| Bottle + horse, in line with the lamp (kettle held out) | 0.38 | 0.26 |
| All three | 0.34 | **0.08** |

With all three objects the offset drops from 0.34 to 0.08; for the collinear pair only from 0.38 to 0.26.

![attic shadow maps, versions](assets/attic_shadow_maps_v2.jpg)

*Shadows seen from above, one held-out object per row (horse, bottle, kettle). Kettle row: the shadow of the first
version points in the wrong direction, the second version less so; it still does not match the truth.*

Limits of this subsection:

- **With the second version the kettle is only 1.1 dB above ComGS with probes**, and the light is still off by 0.26.
  The fit error where the search stops and at the true place differ by 1 % (0.00181 against 0.00183); two collinear
  objects cannot tell these two places apart.
- The second version needs at least two picture sets (they are compared with each other); it cannot be used with a
  single object.
- The second version was not re-run on the virtual desk scene above; the table of 7 combinations is from the first
  version, and the second version was run on 4 of them only (the three pairs and all three objects).
- The DINOv2 and OpenVLA tests in the next section use the pictures of the first version and were not re-run.
- Tried without success: judging from the fit error whether the light is pinned down (the collinear pair looked more
  certain than the two well-determined pairs); an upright tube instead of a disc as the light's shape; letting the
  objects also block ambient light from a hemisphere.
- Still one scene and three objects.

### Do models used by robots care whether the shadow is right? (2026-12-12)

The same pictures (three held-out objects × 72 views). For each view the pictures of the different methods differ only
in the shadow; everything else is identical.

Features from DINOv2 (base; the vision backbone of many robot policies), distance to the features of the true picture
(1 − cosine similarity, × 1000, mean over patches; lower is closer to the truth):

| Picture | Distance (mean of 216 views) | 95 % interval |
|---|---|---|
| No shadow | 122.9 | 118.6–127.5 |
| ComGS (probes) | 124.5 | 120.1–129.1 |
| ComGS (traced) | 123.4 | 119.1–127.9 |
| Ceiling grid of lights | 119.5 | 115.1–124.3 |
| **Recovered area lights** | **117.4** | 113.0–122.2 |
| Upper bound: true shadow map | 114.3 | 110.0–119.1 |

Paired per view: ours is 6.0 closer than ComGS traced (interval 5.2–6.8) and closer to the truth in 90 % of the views;
5.5 closer than "no shadow", closer in 88 % of the views.

**Conclusion: this is a small improvement.** The shadow covers a small part of the picture: inside the shadow region the
difference in picture quality is large (about 4 dB, see the table above), but spread over the features of the whole
picture the total difference between "no shadow" and "exactly right shadow" is only 8.6 (about 7 %), of which our method
recovers about 64 %. The rest of the distance comes from differences between the Gaussian reconstruction and the true
picture that have nothing to do with shadows. What can be said at this point is "clearly more accurate in the shadow
region, a small gain on whole-picture measures", not "markedly more realistic for robot perception".

**Measured once more with a robot policy** (OpenVLA 7B, 4-bit quantised; takes one picture and one instruction and
outputs a 7-dimensional action). The reference is the action it outputs for the true picture; measured is how far its
output moves for each other picture (mean absolute difference of the expected action per dimension, normalised units
× 1000; mean over the two instructions "pick up the …" and "move the … to the right side of the table"; 216 views).
The pictures were fed in two ways, the whole 16:9 frame and the centre 4:3 part:

| Picture | Whole frame | 95 % interval | Centre 4:3 | 95 % interval |
|---|---|---|---|---|
| No shadow | 187.3 | 175.7–198.4 | 191.4 | 179.6–203.3 |
| ComGS (probes) | 157.8 | 148.4–167.2 | 159.2 | 150.7–168.1 |
| ComGS (traced) | 158.1 | 148.9–167.6 | 167.4 | 157.8–177.5 |
| Ceiling grid of lights | 158.5 | 148.1–168.9 | 162.5 | 152.8–171.9 |
| **Recovered area lights** | **148.9** | 139.8–158.3 | **150.7** | 142.3–159.7 |
| Upper bound: true shadow map | 147.6 | 138.7–156.4 | 148.7 | 140.5–157.1 |
| For scale: camera moved to the neighbouring view | 274.1 | 261.7–286.5 | 280.5 | 268.7–292.1 |

Paired per view (negative = ours closer to the truth): against ComGS traced −9.2 (interval −15.6…−2.9) and −16.7
(−24.0…−9.1); against ComGS probes −8.9 (−13.7…−3.8) and −8.5 (−14.3…−2.9). Ours is closer to the truth in 56–64 % of
the views.

**What can be said:**

- **The policy cares whether there is a shadow.** From "no shadow" to "exactly right shadow" the action deviation drops
  by about 21–22 % (the interval excludes zero for both ways of feeding the picture).
- **Our method is essentially at the upper bound**: it closes about 95 % of that gap; ComGS closes 56–75 %.
- **The margin of our method over ComGS is small.** It holds in the mean for both ways of feeding the picture, but ours
  is closer to the truth in only slightly more than half of the views. Per object, with the whole frame the horse and
  the bottle show no difference from ComGS traced (167 vs 170, 152 vs 152); with the 4:3 crop all three are closer.
  So the conclusion is "the policy clearly cares about having a roughly right shadow and cares only slightly about how
  accurate that shadow is".

**What cannot be said, and the hard limits of this test:**

- No robot arm is in the pictures and no task is executed: the test measures how far the policy's output is moved, not
  task success. In some views the model outputs extreme actions, which shows these pictures are away from its training
  data.
- Even with the exactly right shadow the deviation is still about 148, more than half of the difference between
  neighbouring views: most of it comes from other differences between the Gaussian reconstruction and the true picture.
- One model, one scene, three objects.
- The action the model generates step by step and the action obtained in this test from one forward pass disagree in
  28 of 864 cases (numerical near-ties).

## Earlier result on real photos (object removal, earlier light model)

Public data 3DGS-CD (a real desk, photographed before and after an object is taken away): the object is deleted
together with its shadow and compared with the real "after" photos. PSNR in the region of the former shadow:

| Classical 2D inpainting | LaMa | Object deleted only | OSOR | RORem | ObjectClear | This project |
|---|---|---|---|---|---|---|
| 20.3 | 21.5 | 21.9 | 22.1 | 22.3 | 23.4 | **24.4** |

Mean of three scenes. Each scene has only 4 photos that can be scored and the three scenes are the same desk, so
differences below 1 dB do not count; the patch where the object stood is still visible.

## Code

`capture/` is the virtual capture (the generator of the benchmark data of this test). It needs Blender (tested on 5.3):

```shell
blender --background --factory-startup --python capture/blender_capture.py -- <output dir> <seed> \
        --res 512 --objects 6 --tests 3 --train 80 --test 20 --samples 128
python capture/cap_preview.py <output dir>/cap_<seed>        # preview picture
```

Output: `meta.json` (the true lights, the object library, the poses of every capture) and one `.npz` per capture
(linear images, object masks, cameras, top-view ground truth). One scene takes about 30 minutes on an RTX 4060 laptop.

The code for reconstruction, light fitting, composition and scoring will be released with the paper.

## Related work

Sato, Sato, Ikeuchi "Illumination from Shadows" (2003); Jiddi et al. (2018, position of a point light from shadow
brightness ratios with a depth camera); Swedish et al. "Objects as Cameras" (ICCV 2021); ComGS (ICLR 2026);
GauComp (CGF 2026); LightHarmony3D; GraftRay; AEGIR; LightFuse; CObL; 3DGS-CD (data set); Remove360 (data set).
In a search up to 2026-12-12 no work was found that combines "empty desk as the denominator + 3-D area lights +
verification on arrangements that were never captured"; if something was missed, please point it out in the Issues.

## Contact

GitHub Issues, or [@wuodmm-star](https://github.com/wuodmm-star).
