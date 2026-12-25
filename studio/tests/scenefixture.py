"""A made-up scene of the game (.paseq, .paseqc, .pastage), built with the Studio's own writer: no file of the game is in the tests.

PLAY_0 0-1 s, SCENE_1 (a cutscene of 10 s), PLAY_2 1 s, SCENE_3 (a second cutscene of 4 s), then the end. In SCENE_1: Kliff moves for the whole time, has
a worried face at 1-4 s, says a line at 2 s and one at 6 s (with lips); a soldier moves in a loop and breathes; three shots:
camera_1 0-3 s, camera_2 3-7 s, camera_1 7-10 s; camera_1 glides, and jumps to another place when its second shot begins.
With places=True the scene also says where the two stand: Kliff at (1, 0, 2), from 4 s on at (3, 0, 2) and turned by 90 degrees; the soldier at (-1, 0, 0).
With cams=True the cameras are built as in the game: a place track (camera_1 at (0, 1, 5), camera_2 at (4, 2, 0) turned by 90 degrees, held by
the soldier until 5 s) and, inside the camera itself, how far away is sharp; the third shot of SCENE_1 is not there (the player's camera).
With fades=True the soldier is not to be seen until he is faded in between 2 and 3 s, and camera_2 zooms from 40 to 20 degrees in its shot."""
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sceneio as S  # noqa: E402

I, F, B, U, T = ("int32", 0, 4), ("float", 0, 4), ("bool", 0, 1), ("uint32", 0, 4), ("staticstringA", 1, 1)
LIST, ONE, OPT, NUMS, TEXTS = ("ReflectObjectPtr", 7, 0), ("ReflectObject", 4, 8), ("ReflectObjectPtr", 5, 8), ("uint32", 3, 4), ("staticstringA", 10, 0)
NODE = [("_childNodeList",) + LIST, ("_nodeId",) + U]
SEG = NODE + [("_rowIndex",) + U, ("_startTimePiece",) + I, ("_timePieceLength",) + I, ("_fadeInLength",) + I, ("_fadeOutLength",) + I]
CLIP = [("_startBlendingTime",) + F, ("_endBlendingTime",) + F, ("_startOffset",) + F, ("_playSpeed",) + F, ("_isLoop",) + B, ("_animationName",) + ONE, ("_preloadAnimationNodeId",) + U, ("_useRelativeMoveControlBoneTransform",) + B]
TIMELINE = [("_nodeId",) + U, ("_timelineName",) + T, ("_tagList",) + TEXTS, ("_startTimePiece",) + I, ("_endTimePiece",) + I, ("_startOffsetTimePiece",) + I]
BODY = [("_key",) + U, ("_targetActorNodeIdList",) + NUMS, ("_startTimePiece",) + I, ("_endTimePiece",) + I, ("_animationName",) + T, ("_startOffset",) + F, ("_isLoop",) + B, ("_playSpeed",) + F]
CLASSES = {
    "Sequencer": [("_endTimePiece",) + I, ("_subTimelinePlayerList",) + LIST, ("_timelineRootNode",) + ONE],
    "TimelinePlayer": [("_startTimePiece",) + I, ("_endTimePiece",) + I, ("_data",) + ONE],
    "GameData_Timeline": TIMELINE,
    "TimelineRootNode": NODE + [("_lastNodeId",) + U],
    "ControllerTrackNode": NODE + [("_updateOrderList",) + NUMS],
    "CharacterActorTrackNode": NODE + [("_controlTargetId",) + U, ("_nameForEditor",) + T, ("_updateOrderList",) + NUMS, ("_actorTrackNodeData",) + ONE, ("_initTransform", "float", 3, 4), ("_boneScaleForMoveControlBone",) + F],
    "SequencerTransformTrackNode": NODE + [("_updateOrderList",) + NUMS],
    "SpawnableSceneObjectTrackNode": NODE + [("_controlTargetId",) + U, ("_nameForEditor",) + T, ("_updateOrderList",) + NUMS],
    "ActorTrackNodeData_CurrentControl": [("_spawnCharacterKey",) + U],
    "ActorTrackNodeData_SpawnCharacter": [("_spawnCharacterKey",) + U],
    "TimelineEventDataTrackNode": NODE + [("_eventDataMetaName",) + T],
    "TimelinePropertyTrackNode": NODE + [("_propertyName",) + T],
    "TimelineSubTimelineNode": NODE,
    "TimelineSectionSegmentNode": SEG + [("_sectionName",) + T, ("_startOffsetFrame",) + I, ("_skipFrameDatas",) + LIST],
    "TimelineSegmentNode": SEG,
    "TimelineSegmentNode_EventData": SEG + [("_eventData",) + OPT],
    "TimelineKeyFrameListNode": NODE + [("_channelIndex",) + U],
    "TimelineFloatKeyFrameNode": NODE + [("_startTimePiece",) + I, ("_innerTangent",) + F, ("_outerTangent",) + F, ("_value",) + F],
    "CameraSelectorEventData": [("_controlTargetId",) + U],
    "CameraParameterPresetEventData": [("_cameraParameterPresetName",) + T],
    "GameBodyAnimationEventData": CLIP + [("_gamePlayDataEvent",) + OPT],
    "GameFaceAnimationEventData": CLIP,
    "ResourceReferencePath_Animation": [("_path",) + T],
    "GameData_TimelineEvent_BodyAnimation": BODY,
    "GameCharacterSubtitleEventData": [("_dialogDataList",) + LIST],
    "CommonDialogData": [("_isVisible",) + B, ("_subtitleStringKey",) + T],
}
FADES = {
    "GameCharacterActorOpacityEventData": [("_dataId",) + U, ("_opacity",) + F],
    "TimelineNewKeyFrameListNode": NODE + [("_channelIndex",) + U, ("_variableType",) + U, ("_propertyName",) + T, ("_propertyDataType",) + T],
}
EXTRA = {   # what only some scenes describe
    "TimelineSkipFrameData": [("_skipStartFrame",) + I, ("_skipEndFrame",) + I],
    "GameEmotionAnimationEventData": [("_emotionAnimationName",) + T, ("_startOffset",) + F, ("_intensity",) + F, ("_fadeInTime",) + F, ("_fadeOutTime",) + F],
}
GAME = {"SequencerGamePlayDataFile": [("_timelineList",) + LIST, ("_timelineEventList",) + LIST], "GameData_Timeline": TIMELINE,
        "GameData_TimelineEvent_BodyAnimation": BODY, "GameData_TimelineEvent_Control_AI": BODY[:4]}
SCENE = "cd_seq_quest_test_0100"
KLIFF, SOLDIER = 0x20000002, 0x20000004


def blank(classes, root, paseq):
    """An empty file that knows these classes."""
    f = S.SceneFile.__new__(S.SceneFile)
    f.base = 16 if paseq else 0
    f.prefix = bytes(f.base) + S.MAGIC + bytes(S.HEAD - 4)
    f.classes = [(n, [(a, t, k, z, 0x1008 if k == 7 else 0) for a, t, k, z in fs]) for n, fs in classes.items()]
    f.fields = [{x[0]: i for i, x in enumerate(c[1])} for c in f.classes]
    f.indexed, f.texts, f._by_text, f.data, f.tail = [], {}, None, None, bytes(36)
    f.start, f.gap, f.root_pad = (S.U32.pack(1), bytes(4), 0) if paseq else (b"", b"", 0)
    f.root = f.make(root)
    return f


def build(ids=100, late=0.0, emotions=True, skips=False, without_line=False, places=False, fades=False, cams=False):
    """The three files. ids: from where nodes are numbered; late: every event of SCENE_1 comes this much later (an update of the game)."""
    classes = dict(CLASSES, **{k: v for k, v in EXTRA.items() if k != "TimelineSkipFrameData" or skips}, **(FADES if fades else {}), **({"GameAttachEventData": [("_targetControlTargetId",) + U, ("_targetObjectBoneName",) + T, ("_attachMyBoneName",) + T, ("_attachRule",) + U]} if cams else {}))
    if not emotions: classes.pop("GameEmotionAnimationEventData")
    f, g = blank(classes, "Sequencer", True), blank(GAME, "SequencerGamePlayDataFile", False)
    n = [ids]
    t = lambda s: int(round(s * 3600))
    S0 = 3600

    def node(cls, **v):
        n[0] += 1
        return f.make(cls, _nodeId=v.pop("_nodeId", n[0]), **v)

    def hang(o, *kids):
        o.set_items("_childNodeList", list(kids))
        if o.field("_updateOrderList") is not None: o["_updateOrderList"] = list(range(len(kids)))
        return o

    def seg(a, b, data=None, cls="TimelineSegmentNode_EventData", shift=True, **v):
        at = S0 + t(a) + (t(late) if shift and a > 0 else 0)
        s = node(cls, _startTimePiece=at, _timePieceLength=S0 + t(b) + (t(late) if shift and b < 10 else 0) - at - 1, **v)
        if data is not None: s["_eventData"] = data
        return s

    def track(kind, *segs): return hang(node("TimelineEventDataTrackNode", _eventDataMetaName=kind), *segs)

    def curve(name, *segs):
        out = []
        for a, b, keys in segs:
            ks = [node("TimelineFloatKeyFrameNode", _startTimePiece=S0 + t(x), _value=v, _innerTangent=-s, _outerTangent=s) for x, v, s in keys]
            out.append(hang(seg(a, b, cls="TimelineSegmentNode", shift=False), hang(node("TimelineKeyFrameListNode"), *ks)))
        return hang(node("TimelinePropertyTrackNode", _propertyName=name), *out)

    def path(p): return f.make("ResourceReferencePath_Animation", _path="character/motion/%s.paa" % p)
    events = []

    def event(cls, who, a, b, **v):
        o = g.make(cls, _key=0x60000000 + len(events), _targetActorNodeIdList=[who], _startTimePiece=a, _endTimePiece=b - 1, **v)
        events.append(o)
        return o

    def body(who, a, b, name, loop=0, offset=0.0, speed=None):
        key = 0x60000000 + len(events)
        s = seg(a, b, shift=False, _nodeId=key, _fadeInLength=1080)
        x, y = s["_startTimePiece"], s["_startTimePiece"] + s["_timePieceLength"] + 1
        event("GameData_TimelineEvent_BodyAnimation", who, x, y, _animationName=name, _startOffset=offset, _isLoop=loop)
        d = f.make("GameBodyAnimationEventData", _startBlendingTime=0.3, _startOffset=offset, _isLoop=loop, _animationName=path(name), _preloadAnimationNodeId=0xFFFFFFFF)
        if speed: d["_playSpeed"] = speed
        d["_gamePlayDataEvent"] = f.make("GameData_TimelineEvent_BodyAnimation", _key=key, _startTimePiece=x, _endTimePiece=y - 1)
        s["_eventData"] = d
        return s

    def line(a, b, key, seen=1):
        d = f.make("GameCharacterSubtitleEventData")
        d.set_items("_dialogDataList", [f.make("CommonDialogData", _isVisible=seen, _subtitleStringKey=key)])
        return seg(a, b, d)

    def lips(a, b): return seg(a, b, f.make("GameFaceAnimationEventData", _startBlendingTime=0.3, _startOffset=0.0, _isLoop=0, _animationName=path("lips")))
    event("GameData_TimelineEvent_Control_AI", SOLDIER, 0, S0)
    kliff_body = body(KLIFF, 0, 10, "kliff_talk", offset=1.0, speed=0.5)
    soldier = body(SOLDIER, 0, 10, "soldier_idle", loop=1)
    kliff_late = body(KLIFF, 11, 15, "kliff_end")
    event("GameData_TimelineEvent_Control_AI", SOLDIER, S0 + t(10), S0 + t(11))
    lines = [line(2, 5, "test_0100_player_00001"), line(6, 10, "test_0100_player_00002"), line(12, 14, "test_0100_player_00003")]
    if without_line: del lines[1]
    kliff = [track("GameBodyAnimationEventData", kliff_body, kliff_late), track("GameCharacterSubtitleEventData", *lines),
             track("GameFaceAnimationEventData", lips(2, 9))]
    if emotions:
        kliff.append(track("GameEmotionAnimationEventData", seg(1, 4, f.make("GameEmotionAnimationEventData", _emotionAnimationName="Worry", _fadeOutTime=0.0))))
    actor = lambda i, target, name, kind, key: node("CharacterActorTrackNode", _nodeId=i, _controlTargetId=target, _nameForEditor=name,
                                                    _actorTrackNodeData=f.make(kind, _spawnCharacterKey=key))
    a1 = hang(actor(KLIFF, 256, "Kliff", "ActorTrackNodeData_CurrentControl", 1), *kliff)
    a2 = hang(actor(SOLDIER, 257, "NHM_Test_Soldiers_OneHandSword_6", "ActorTrackNodeData_SpawnCharacter", 77),
              track("GameBodyAnimationEventData", soldier), track("GameCharacterSubtitleEventData", line(8, 9, "test_0100_npc_00001", seen=0)))
    if places:
        def spot(o, *rows):
            tracks = []
            for name, k in (("_position", 1), ("_rotation", 2)):
                segs = []
                for row in rows:
                    lists = [hang(node("TimelineKeyFrameListNode", _channelIndex=c), node("TimelineFloatKeyFrameNode", _startTimePiece=S0 + t(row[0]), _value=float(v))) for c, v in enumerate(row[1 + k])]
                    segs.append(hang(seg(row[0], row[1], cls="TimelineSegmentNode", shift=False), *lists))
                tracks.append(hang(node("TimelinePropertyTrackNode", _propertyName=name), *segs))
            hang(o, hang(node("SequencerTransformTrackNode"), *tracks), *o.items("_childNodeList"))
        spot(a1, (0, 4, (1, 0, 2), (0, 0, 0)), (4, 10, (3, 0, 2), (0, 90, 0)), (11, 15, (5, 0, 5), (0, 0, 0)))
        spot(a2, (0, 10, (-1, 0, 0), (0, 0, 0)))
    if fades:
        def seen(a, b, *keys):                                       # (as in the game: the event's own number is only what its first key says)
            x = seg(a, b, f.make("GameCharacterActorOpacityEventData", **({} if keys[0][1] else {"_opacity": 0.0})), shift=False)
            ks = [node("TimelineFloatKeyFrameNode", _startTimePiece=S0 + t(k), **({"_value": float(v)} if v else {})) for k, v in keys]
            return hang(x, hang(node("TimelineNewKeyFrameListNode", _variableType=1, _propertyName="_opacity", _propertyDataType="float"), *ks))
        a2.set_items("_childNodeList", a2.items("_childNodeList") + [track("GameCharacterActorOpacityEventData", seen(0, 5, (0, 0), (2, 0), (3, 1)), seen(5, 10, (5, 1)))])
    pick = lambda a, b, cam: seg(a, b, f.make("CameraSelectorEventData", **({"_controlTargetId": cam} if cam else {})), shift=False)
    lens = lambda a, b, name: seg(a, b, f.make("CameraParameterPresetEventData", _cameraParameterPresetName=name), shift=False)
    ctrl = hang(node("ControllerTrackNode"), track("CameraSelectorEventData", pick(0, 3, 300), pick(3, 7, 301), pick(7, 10, 0 if cams else 300), pick(11, 15, 301)))
    cam = lambda i, target, name, *kids: hang(node("SpawnableSceneObjectTrackNode", _nodeId=i, _controlTargetId=target, _nameForEditor=name), *kids)
    f1 = 1 / 60
    c1 = cam(0x20000010, 300, "camera_1", track("CameraParameterPresetEventData", lens(0, 10, "Fov_35_Medium")),
             curve("_position", (0, 10, [(0, 0.0, 0.0), (5 - f1, 5.0, 0.0), (5, 50.0, 0.0), (10, 60.0, 0.0)])))
    c2 = cam(0x20000011, 301, "camera_2", track("CameraParameterPresetEventData", lens(0, 15, "Fov_30_Bust")), curve("_position", (0, 15, [(0, 7.0, 0.0)])),
             *([curve("_fovDegree", (3, 7, [(3, 40.0, 0.0), (7 - f1, 20.0, 0.0)]))] if fades else []))
    if cams:
        prop = lambda name, *kids: hang(node("TimelinePropertyTrackNode", _propertyName=name), *kids)
        def real(i, target, name, lens_, at, turn, *more):
            three = lambda v: hang(seg(0, 15, cls="TimelineSegmentNode", shift=False), *[hang(node("TimelineKeyFrameListNode", _channelIndex=c), node("TimelineFloatKeyFrameNode", _startTimePiece=S0, _value=float(x))) for c, x in enumerate(v)])
            return cam(i, target, name, prop("_components", track("CameraParameterPresetEventData", lens_), prop("_camera", curve("_focusDistance", (0, 15, [(0, 3.0, 0.0)])))),
                       hang(node("SequencerTransformTrackNode"), prop("_position", three(at)), prop("_rotation", three(turn))), *more)
        held = seg(0, 5, f.make("GameAttachEventData", _targetControlTargetId=257), shift=False)
        c1 = real(0x20000010, 300, "camera_1", lens(0, 10, "Fov_35_Medium"), (0, 1, 5), (0, 0, 0))
        c2 = real(0x20000011, 301, "camera_2", lens(0, 15, "Fov_30_Bust"), (4, 2, 0), (0, 90, 0), track("GameAttachEventData", held))
    parts = [("PLAY_0", 0, S0, ["Timeline.branch(SCENE_1)"]),
             ("SCENE_1", S0, S0 + t(10), ["Timeline.set_cutScene(True)", "Timeline.condition_timelineEnd()", "Timeline.branch(PLAY_2)"]),
             ("PLAY_2", S0 + t(10), S0 + t(11), ["Player.condition_kill(Enemy_00)", "Timeline.branch(SCENE_3)"]),
             ("SCENE_3", S0 + t(11), S0 + t(15), ["Timeline.set_cutScene(Battle)", "Timeline.condition_timelineEnd()", "Timeline.branch(Terminate)"])]
    players, halves, secs = [], [], []
    for i, (name, a, b, tags) in enumerate(parts):
        v = dict(_nodeId=0x40000000 + i, _timelineName=name, _tagList=tags, _startTimePiece=a, _endTimePiece=b - 1)
        players.append(f.make("TimelinePlayer", _startTimePiece=a, _endTimePiece=b - 1, _data=f.make("GameData_Timeline", **v)))
        halves.append(g.make("GameData_Timeline", **v))
        secs.append(node("TimelineSectionSegmentNode", _nodeId=0x40000000 + i, _startTimePiece=a, _timePieceLength=b - a - 1, _sectionName=name))
    if skips: secs[1].set_items("_skipFrameDatas", [f.make("TimelineSkipFrameData", _skipStartFrame=480, _skipEndFrame=510)])
    tree = hang(node("TimelineRootNode", _nodeId=0), a1, a2, ctrl, c1, c2, hang(node("TimelineSubTimelineNode"), *secs))
    tree["_lastNodeId"] = n[0] + 1
    f.root["_endTimePiece"] = S0 + t(15) - 1
    f.root["_timelineRootNode"] = tree
    f.root.set_items("_subTimelinePlayerList", players)
    g.root.set_items("_timelineList", halves)
    g.root.set_items("_timelineEventList", events)
    word = lambda s: struct.pack("<I", len(s)) + s.encode()
    stage = word("quest/stagechart_common2")
    follow = {"SCENE_1": "PLAY_2", "SCENE_3": "Terminate"}
    for name, _a, _b, _t in parts:
        stage += word(name) + b"\1\0\0\0\1\0"
        if name in follow:
            stage += word("ExistTimeline(%s) && Timeline.condition_timelineEnd()" % follow[name]) + bytes(4) + b"\1\1\7" + word("Timeline") + bytes(13) + \
                b"\x0f\x43\6\0\0\0\0\0\2\4" + word(follow[name])
        else: stage += word("Player.condition_kill(Enemy_00)") + bytes(8) + b"\2\4" + word("SCENE_1" if name == "PLAY_0" else "SCENE_3")
        stage += bytes(58)
    return {".paseq": f.write(), ".paseqc": g.write(), ".pastage": stage}
