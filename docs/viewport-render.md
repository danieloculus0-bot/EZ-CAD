# Viewport and presentation workspace

## Compatibility goals

Reference workflows (independent implementation, no copied product assets or source):

- Autodesk Inventor: https://help.autodesk.com/cloudhelp/2027/ENU/Inventor-Help/files/GUID-8D59A8BF-49A8-4214-A3A7-F184DB73E68F.htm
- Inventor visual presets: https://help.autodesk.com/cloudhelp/2027/ENU/Inventor-Help/files/GUID-65A2AE3E-854E-4984-9F38-D7BE391183AB.htm
- SOLIDWORKS display tools: https://help.solidworks.com/2021/English/SolidWorks/acadhelp/c_Display_Functions.htm
- SOLIDWORKS middle mouse navigation: https://help.solidworks.com/2010/english/SolidWorks/sldworks/LegacyHelp/Sldworks/Display/Middle_Mouse_Button_Functions.htm

Default: orthographic shaded with edges, lightweight CPU rendering; no GPU context created until explicitly requested. Display dropdown exposes Shaded, Shaded with Edges, Wireframe, Hidden Lines Removed, Hidden Lines Visible, Shaded with Hidden Edges, Technical Illustration, and Mesh Wireframe. Hidden line display uses raster depth and sampled CAD edges, not an exact OCCT drawing projection. Organic edge display uses boundary/crease approximations. GPU acceleration supports shaded, shaded with edges and technical illustration; line modes stay on CPU. GPU buffers are cached by geometry object; failed GPU creation falls back to CPU. Higher-quality GPU lighting is optional.

Inventor profile: MMB pan, Shift+MMB orbit, wheel zoom, double MMB fit, existing F2/F3/F4. SOLIDWORKS-inspired profile: MMB orbit, Ctrl+MMB pan, Shift+MMB zoom. Sketch mode remains pan/zoom. Cursor-centered wheel zoom and inversion selectable. Standard views include all six principal directions plus isometric and home/fit. The current view remains orthographic. Perspective, section analysis, selection isolation, custom saved views and precise analytic silhouette display remain open.

## Render

The Render button opens a separate modal presentation workspace with the current model geometry and camera orientation captured; it does not alter feature history, measurements, exports or navigation settings.

- Quick Render: 960 x 640, one raster sample.
- Full Progressive Render: 1280 x 854, sixteen jittered samples with alpha-correct accumulation. Cancellable between samples; export current completed preview as PNG.
- Independent ground shadow and background checkboxes. Shadows are projected onto the model's bottom plane, not self-shadowing or ray tracing.
- Studio gradient, custom PNG/JPEG/WebP flat image, or 2:1 equirectangular panorama with yaw adjustment. No image upload/network request. Source limited to 20 MB and 40 megapixels, downscaled to at most 4096 pixels per axis. Disabled background gives transparent PNG.
- Render requires available WebGL 2 (hardware or software). Progressive sampling is antialiasing, not path tracing or physically based lighting. Panorama is a visual environment, not HDR illumination, stereo VR or headset support.

Tests exercise mode switching, unchanged model JSON, optional WebGL, PNG signature and alpha coverage, 16-sample completion, and custom background pixels. Physical GPU performance and visual inspection remain separate from automated browser acceptance.
