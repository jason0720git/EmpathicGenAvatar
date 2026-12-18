// Offline editor runner for an isolated SERA-Unity HDRP copy. No Play mode, no scene save.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using SERA.EmpathicBehavior;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;
using UnityEngine.SceneManagement;

public static class SeraRigCapture
{
    [Serializable] class Clip { public Target[] frames; }
    [Serializable] class Target { public string[] keys; public float[] weights; public float pitch, yaw, roll, x, y, closure; }
    const BindingFlags Flags = BindingFlags.NonPublic | BindingFlags.Instance;

    public static void Run()
    {
        var folder = Environment.GetEnvironmentVariable("SERA_CAPTURE_OUTPUT");
        var clip = JsonUtility.FromJson<Clip>(File.ReadAllText(Path.Combine(folder, "clip.json")));
        var scene = EditorSceneManager.OpenPreviewScene("Assets/SERA/Scenes/KYU-KEAD-1st-HDRP.unity");
        try
        {
            var all = scene.GetRootGameObjects().SelectMany(r => r.GetComponentsInChildren<Component>(true)).Where(c => c).ToArray();
            foreach (var b in all.OfType<MonoBehaviour>())
                if (b.GetType().Assembly == typeof(EmpathicEmotion).Assembly) b.enabled = false;
            var face = all.OfType<EmpathicBehaviorManager>().Single().empathicEmotion;
            var skin = face.faceRenderer;
            for (var t = skin.transform; t; t = t.parent) t.gameObject.SetActive(true);
            face.autoBindReferences = false;
            typeof(EmpathicEmotion).GetMethod("BuildBlendshapeCacheIfNeeded", Flags).Invoke(face, new object[]{true});
            var groups = (Dictionary<string,List<int>>)typeof(EmpathicEmotion).GetField("_groups", Flags).GetValue(face);
            var brow = typeof(EmpathicEmotion).GetMethod("MirrorBrowWeightFromFace", Flags);
            var blink = all.OfType<BaseBlink>().Single();
            blink.autoBind = false;
            blink.faceRenderer = skin;
            typeof(BaseBlink).GetMethod("BuildCacheIfNeeded", Flags).Invoke(blink, new object[]{true});
            var applyBlink = typeof(BaseBlink).GetMethod("ApplyAdditiveBlink", Flags);
            var rig = all.OfType<EmpathicEyeContact>().Single();
            var head = rig.agentHeadBone;
            var eyes = new[]{rig.agentLeftEye, rig.agentRightEye};
            var head0 = head.rotation;
            var eyes0 = eyes.Select(e => e.localRotation).ToArray();
            var camera = all.OfType<Camera>().First(c => c.name == "Main Camera");
            camera.enabled = false;
            camera.gameObject.SetActive(true);
            camera.scene = scene;
            // TAA reuses the previous target when rendering unrelated probes.
            camera.GetComponent<HDAdditionalCameraData>().antialiasing = HDAdditionalCameraData.AntialiasingMode.None;
            var center = .5f * (eyes[0].position + eyes[1].position) - .077f * Vector3.up;
            var front = Vector3.ProjectOnPlane(camera.transform.position - center, Vector3.up).normalized;
            var basis = Quaternion.LookRotation(front);
            camera.transform.SetPositionAndRotation(center + .85f * front, Quaternion.LookRotation(-front));
            camera.usePhysicalProperties = false;
            camera.orthographic = false;
            camera.nearClipPlane = .03f;
            camera.fieldOfView = 24f;
            camera.aspect = 1;
            camera.rect = new Rect(0,0,1,1);
            camera.lensShift = Vector2.zero;
            var rt = new RenderTexture(512,512,24,RenderTextureFormat.ARGB32);
            rt.Create();
            var image = new Texture2D(512,512,TextureFormat.RGB24,false);
            var baked = new Dictionary<SkinnedMeshRenderer,Mesh>();
            foreach (var r in all.OfType<SkinnedMeshRenderer>().Where(r => r.enabled && r.gameObject.activeInHierarchy))
            {
                var go = new GameObject("Offline mesh");
                SceneManager.MoveGameObjectToScene(go, scene);
                go.transform.SetPositionAndRotation(r.transform.position, r.transform.rotation);
                go.transform.localScale = r.transform.lossyScale;
                var mesh = new Mesh();
                go.AddComponent<MeshFilter>().sharedMesh = mesh;
                go.AddComponent<MeshRenderer>().sharedMaterials = r.sharedMaterials;
                r.enabled = false;
                baked.Add(r, mesh);
            }
            Debug.Log("SERA_RIG " + skin.name + " " + head.name + " " + eyes[0].name + " " + eyes[1].name);
            File.WriteAllLines(Path.Combine(folder, "bindings.txt"), groups.Select(e => e.Key + " " +
                string.Join(",", e.Value.Select(skin.sharedMesh.GetBlendShapeName))));
            // Warm up the render pipeline before emitting the neutral frame.
            for (int k = -3; k < clip.frames.Length; k++)
            {
                var f = clip.frames[Math.Max(0,k)];
                head.rotation = basis * Quaternion.Euler(f.pitch, f.yaw, f.roll) * Quaternion.Inverse(basis) * head0;
                var relative = head.rotation * Quaternion.Inverse(head0) * basis;
                for (int i = 0; i < eyes.Length; i++)
                    eyes[i].rotation = relative * Quaternion.Euler(-8*f.y, -12*f.x, 0) *
                        Quaternion.Inverse(relative) * eyes[i].parent.rotation * eyes0[i];
                for (int j = 0; j < skin.sharedMesh.blendShapeCount; j++)
                {
                    skin.SetBlendShapeWeight(j, 0);
                    brow.Invoke(face, new object[]{j, 0f});
                }
                for (int j = 0; j < f.keys.Length; j++)
                {
                    if (!groups.TryGetValue(f.keys[j], out var indices) || indices.Count == 0)
                        throw new InvalidOperationException("Unbound SERA action " + f.keys[j]);
                    foreach (int index in indices)
                    {
                        var weight = f.weights[j]*100;
                        skin.SetBlendShapeWeight(index, weight);
                        brow.Invoke(face, new object[]{index, weight});
                    }
                }
                applyBlink.Invoke(blink, new object[]{f.closure*100});
                foreach (var pair in baked) pair.Key.BakeMesh(pair.Value);
                RenderPipeline.SubmitRenderRequest(camera, new RenderPipeline.StandardRequest{destination=rt});
                if (k < 0) continue;
                var previous = RenderTexture.active;
                RenderTexture.active = rt;
                image.ReadPixels(new Rect(0,0,512,512),0,0);
                image.Apply();
                RenderTexture.active = previous;
                File.WriteAllBytes(Path.Combine(folder, k.ToString("D4") + ".png"), image.EncodeToPNG());
                if (k%50 == 0) Debug.Log("SERA_RIG frame " + k);
            }
            foreach (var mesh in baked.Values) UnityEngine.Object.DestroyImmediate(mesh);
            UnityEngine.Object.DestroyImmediate(image);
            rt.Release();
            UnityEngine.Object.DestroyImmediate(rt);
            Debug.Log("SERA_RIG PASS " + clip.frames.Length);
        }
        finally { EditorSceneManager.ClosePreviewScene(scene); }
    }
}
