// Install in Assets/Editor of a disposable SERA HDRP project with capture_speech.ps1.
// Run the normal companion scene and sample the actual output of its WebRTC player.
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using SERA.Audio2Face;
using SERA.Conversation;
using SERA.EmpathicBehavior;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.Rendering;
using UnityEngine.Rendering.HighDefinition;

[InitializeOnLoad]
public static class SeraSpeechCapture
{
    const string Key = "Ditto.SeraCapture";
    static string Folder => Environment.GetEnvironmentVariable("SERA_VOICE_AUDIT_DIR");
    static readonly string[] Inputs = {
        "드디어 면접에 합격했어요! 한 문장으로 짧게 축하해 주세요.",
        "그런데 새 직장에서 실수할까 봐 너무 걱정돼요. 한 문장으로 위로해 주세요.",
        "지금은 조금 안심이 돼요. 첫 출근을 앞둔 저에게 짧게 한마디 응원해 주세요.",
        "정말 뜻밖에도 첫 출근 날 친구를 만났어요! 짧게 같이 기뻐해 주세요."
    };
    [Serializable] class Record
    {
        public int turn, frame, sample, queue, sdk, mode;
        public float elapsed, rms;
        public bool speaking;
        public string stance, move;
        public float strength;
        public Vector3 head, left, right;
        public Quaternion headWorld, leftLocal, rightLocal;
        public float[] weights;
    }
    static int turn, index, last = -1;
    static float start, deadline, readyAt, next;
    static bool heard;
    static ConversationManager manager;
    static RealtimeManager rt;
    static Audio2FaceController a2f;
    static EmpathicEmotion face;
    static SkinnedMeshRenderer mesh;
    static Transform head, left, right;
    static Quaternion basis, head0, left0, right0;
    static Camera view;
    static RenderTexture target;
    static Texture2D pixels;
    static object audio, audit;
    static StreamWriter log;
    static object Get(object obj, string name) => obj.GetType().GetField(name,
        BindingFlags.Instance | BindingFlags.NonPublic | BindingFlags.Public).GetValue(obj);

    static SeraSpeechCapture() => EditorApplication.update += Tick;
    public static void Run()
    {
        if (string.IsNullOrEmpty(Folder) || !Application.isBatchMode || !Environment.GetCommandLineArgs().Contains("-dittoSpeech"))
            throw new InvalidOperationException("Run only in isolated capture mode");
        EditorSceneManager.OpenScene("Assets/SERA/Scenes/Default_HDRP.unity");
        SessionState.SetBool(Key,true);
        EditorApplication.EnterPlaymode();
    }

    static void Tick()
    {
        if (!SessionState.GetBool(Key,false) || !EditorApplication.isPlaying || EditorApplication.isCompiling ||
            last==Time.frameCount || Time.frameCount<15) return;
        last=Time.frameCount;
        try
        {
            float now=Time.realtimeSinceStartup;
            if (!manager)
            {
                Application.runInBackground=true;
                manager=UnityEngine.Object.FindFirstObjectByType<ConversationManager>();
                rt=UnityEngine.Object.FindFirstObjectByType<RealtimeManager>();
                a2f=UnityEngine.Object.FindFirstObjectByType<Audio2FaceController>();
                rt.enableParticipantEngagementGate=false;
                manager.StartConversation();
                manager.SetOperatorMicMuted(true,"capture typed dialogue");
                deadline=now+70;
                Debug.Log("SPEECH connecting");
                return;
            }
            if (now>deadline) throw new TimeoutException($"turn {turn}, connected={rt.IsRealtimeSessionConnected}, sdk={a2f.IsConnected}, sample={index}");
            if (!rt.IsRealtimeSessionConnected || !a2f.IsConnected || !rt.CanSubmitTextMessage && !view) return;
            if (rt.MicSource && rt.MicSource.clip) throw new InvalidOperationException("Expected receive-only mode");
            if (!view)
            {
                audio=Get(rt,"_audioCapture");
                if (audio==null) return;
                audit=Get(audio,"_voicePcmAudit");
                if (audit==null || (int)Get(audit,"count")==0) return;
                Prepare();
                start=now; readyAt=now+2;
            }
            if (now>=next)
            {
                Capture();
                next=now+.016f;
            }
            if (turn>0 && rt.GotFirstAudio) heard=true;
            if (heard && !rt.GotFirstAudio && !rt.IsAssistantSpeechMicGateActive && !rt.InTurn && rt.CanSubmitTextMessage)
            {
                Debug.Log("SPEECH completed "+turn+" "+rt.SemanticStance+" frames="+index);
                heard=false;
                readyAt=now+1.25f;
            }
            if (now<readyAt || !rt.CanSubmitTextMessage) return;
            if (turn==Inputs.Length) { Finish(null); return; }
            if (!manager.TrySubmitTextMessage(Inputs[turn],out var error)) throw new Exception(error);
            Debug.Log("SPEECH sent "+(++turn));
            readyAt=float.PositiveInfinity;
            deadline=now+40;
        }
        catch (Exception e) { Finish(e); }
    }

    static void Prepare()
    {
        face=EmpathicBehaviorManager.Instance.empathicEmotion;
        mesh=face.faceRenderer;
        var rig=UnityEngine.Object.FindFirstObjectByType<EmpathicEyeContact>();
        head=rig.agentHeadBone; left=rig.agentLeftEye; right=rig.agentRightEye;
        head0=head.rotation; left0=left.localRotation; right0=right.localRotation;
        var main=Camera.main;
        var center=.5f*(left.position+right.position)-.052f*Vector3.up;
        var front=Vector3.ProjectOnPlane(main.transform.position-center,Vector3.up).normalized;
        basis=Quaternion.LookRotation(front);
        var go=new GameObject("Speech review");
        view=go.AddComponent<Camera>();
        view.enabled=false;
        view.CopyFrom(main);
        var hd=go.GetComponent<HDAdditionalCameraData>() ?? go.AddComponent<HDAdditionalCameraData>();
        EditorUtility.CopySerialized(main.GetComponent<HDAdditionalCameraData>(),hd);
        hd.antialiasing=HDAdditionalCameraData.AntialiasingMode.None;
        // The scene's depth of field is focused on the distant main camera.
        // Isolate this close-up from its focus distance and the motion shutter.
        var volume=go.AddComponent<Volume>();
        go.layer=30; hd.volumeLayerMask|=1<<30;
        volume.isGlobal=true; volume.priority=100000;
        volume.profile.Add<DepthOfField>().focusMode.Override(DepthOfFieldMode.Off);
        volume.profile.Add<MotionBlur>().intensity.Override(0);
        view.transform.SetPositionAndRotation(center+.87f*front,Quaternion.LookRotation(-front));
        view.usePhysicalProperties=false; view.orthographic=false; view.nearClipPlane=.03f;
        view.fieldOfView=24f; view.aspect=1; view.rect=new Rect(0,0,1,1);
        view.lensShift=Vector2.zero; view.ResetProjectionMatrix();
        target=new RenderTexture(512,512,24,RenderTextureFormat.ARGB32);
        target.Create();
        pixels=new Texture2D(512,512,TextureFormat.RGB24,false);
        File.WriteAllLines(Path.Combine(Folder,"names.txt"),Enumerable.Range(0,mesh.sharedMesh.blendShapeCount).Select(mesh.sharedMesh.GetBlendShapeName));
        log=new StreamWriter(Path.Combine(Folder,"trace.jsonl")){AutoFlush=true};
        Debug.Log($"SPEECH ready {mesh.name} {head.name} {mesh.transform.root.name} mode={a2f.NativeArticulationMode} model={rt.RealtimeResponseModelId}");
    }

    static Vector3 Relative(Quaternion q, Quaternion anchor)
    {
        var v=(Quaternion.Inverse(anchor)*q*anchor).eulerAngles;
        return new Vector3(Mathf.DeltaAngle(0,v.x),Mathf.DeltaAngle(0,v.y),Mathf.DeltaAngle(0,v.z));
    }
    static Vector3 Eye(Transform eye, Quaternion rest)
    {
        var localBasis=Quaternion.Inverse(eye.parent.rotation)*head.rotation*Quaternion.Inverse(head0)*basis;
        return Relative(eye.localRotation*Quaternion.Inverse(rest),localBasis);
    }
    static void Capture()
    {
        if (!ReferenceEquals(Get(audio,"_voicePcmAudit"),audit)) throw new Exception("Playout clock changed");
        int queued=(int)Get(audio,"_nativeDspQueuedFrames");
        int count;
        lock(Get(audit,"gate")) count=(int)Get(audit,"count");
        if (count>=180*(int)Get(audit,"rate")) throw new Exception("Playout buffer full");
        face.TryGetVisibleCompanionAxes(out string move,out string stance,out float strength);
        var row=new Record{turn=turn,frame=Time.frameCount,elapsed=Time.realtimeSinceStartup-start,
            sample=count,queue=queued,speaking=manager.CurrentActivitySnapshot.IsAgentSpeaking,
            sdk=(int)Get(a2f,"<NativeClockPoseUpdates>k__BackingField"),mode=a2f.NativeArticulationMode,
            rms=face.CurrentSpeechProsody.RawRms,move=move,stance=stance,strength=strength,
            head=Relative(head.rotation*Quaternion.Inverse(head0),basis),
            left=Eye(left,left0),right=Eye(right,right0),headWorld=head.rotation,
            leftLocal=left.localRotation,rightLocal=right.localRotation,
            weights=Enumerable.Range(0,mesh.sharedMesh.blendShapeCount).Select(mesh.GetBlendShapeWeight).ToArray()};
        RenderPipeline.SubmitRenderRequest(view,new RenderPipeline.StandardRequest{destination=target});
        var prev=RenderTexture.active;
        try { RenderTexture.active=target; pixels.ReadPixels(new Rect(0,0,512,512),0,0); }
        finally { RenderTexture.active=prev; }
        File.WriteAllBytes(Path.Combine(Folder,index.ToString("D5")+".jpg"),pixels.EncodeToJPG(97));
        log.WriteLine(JsonUtility.ToJson(row));
        if (index++%100==0) Debug.Log($"SPEECH frame={index} pcm={count} sdk={row.sdk} stance={stance}");
    }

    static void Finish(Exception e)
    {
        SessionState.SetBool(Key,false);
        log?.Dispose();
        if (audit!=null) audit.GetType().GetMethod("Save", BindingFlags.Instance | BindingFlags.NonPublic).Invoke(audit,null);
        if (manager) manager.StopConversation();
        if (e!=null) Debug.LogError("SPEECH failed "+e);
        else Debug.Log("SPEECH PASS "+index);
        EditorApplication.Exit(e==null ? 0 : 1);
    }
}
