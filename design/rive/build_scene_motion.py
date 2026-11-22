"""Animations, state machine and view model for the avatar."""
import sys
EYES = ["0:11", "0:13", "0:16", "0:18"]
PUPILS_L, PUPILS_R = ["0:12", "0:17"], ["0:14", "0:19"]
REST_L, REST_R = (46.71, -0.41), (-49.95, -0.50)
LOOK = (105.0, -115.0)            # pupils up and to the right while thinking

def kp(prop, frames, kind="KeyFrameDouble"):
    rows = [f'                <KeyedProperty property="{prop}">']
    for f in frames:
        frame, value, interp = f[0], f[1], f[2]
        ease = f[3] if len(f) > 3 else None
        attrs = f'value="{value}" frame="{frame}" interpolationType="{interp}"'
        if ease:
            rows.append(f'                    <{kind} {attrs}>')
            rows.append(f'                        <CubicEaseInterpolator x1="{ease[0]}" y1="{ease[1]}" x2="{ease[2]}" y2="{ease[3]}"/>')
            rows.append(f'                    </{kind}>')
        else:
            rows.append(f'                    <{kind} {attrs}/>')
    rows.append('                </KeyedProperty>')
    return rows

def ko(obj, *props):
    rows = [f'            <KeyedObject objectId="{obj}">']
    for p in props:
        rows += p
    rows.append('            </KeyedObject>')
    return rows

def anim(name, aid, duration, body):
    return ([f'        <LinearAnimation loopValue="loop" fps="60" duration="{duration}" name="{name}" id="{aid}">'] + body
            + ['        </LinearAnimation>'])

# Idle: three blinks every 6 s, a single one at 2 s and a double one near the end
idle = []
idle += ko("0:10", kp("scaleY", [(0, 1, "hold")]))
idle += ko("0:15", kp("colorValue", [(0, "FF1C1C1C", "hold")], "KeyFrameColor"))
for e in EYES:
    idle += ko(e, kp("scaleY", [(0, 1, "hold"), (120, 1, "linear"), (125, 0.08, "linear"), (133, 1, "hold"),
                               (288, 1, "linear"), (293, 0.08, "linear"), (301, 1, "hold"),
                               (312, 1, "linear"), (317, 0.08, "linear"), (325, 1, "hold")]))
for p in PUPILS_L:
    idle += ko(p, kp("x", [(0, REST_L[0], "hold")]), kp("y", [(0, REST_L[1], "hold")]))
for p in PUPILS_R:
    idle += ko(p, kp("x", [(0, REST_R[0], "hold")]), kp("y", [(0, REST_R[1], "hold")]))

# Think: eyes look up, the face flap keeps falling like a split-flap display
think = []
think += ko("0:10", kp("scaleY", [(0, 1, "hold"), (22, 1, "cubic", (0.55, 0, 0.85, 0.35)), (38, 0.02, "hold"), (48, 0.02, "hold")]))
think += ko("0:15", kp("colorValue", [(0, "FF1C1C1C", "hold"), (22, "FF1C1C1C", "linear"), (38, "FF3C3C3C", "hold")], "KeyFrameColor"))
for e in EYES:
    think += ko(e, kp("scaleY", [(0, 1, "hold")]))
for p in PUPILS_L + PUPILS_R:
    think += ko(p, kp("x", [(0, LOOK[0], "hold")]), kp("y", [(0, LOOK[1], "hold")]))

def cond(value):
    return [
        '                        <TransitionViewModelCondition opValue="equal">',
        '                            <TransitionPropertyViewModelComparator>',
        '                                <BindablePropertyBoolean>',
        '                                    <DataBindContext sourcePathIds="0:40-0:41" propertyKey="634"/>',
        '                                </BindablePropertyBoolean>',
        '                            </TransitionPropertyViewModelComparator>',
        f'                        <TransitionValueBooleanComparator value="{value}"/>',
        '                        </TransitionViewModelCondition>',
    ]

sm = [
    '        <StateMachine name="State Machine 1" id="0:7">',
    '            <StateMachineLayer name="Face" id="0:8">',
    '                <EntryState x="0" y="0">',
    '                    <StateTransition stateToId="0:50"/>',
    '                </EntryState>',
    '                <AnimationState x="160" y="0" animationId="0:30" id="0:50">',
    '                    <StateTransition stateToId="0:51" duration="150" enableEarlyExit="true">',
    *cond("true"),
    '                    </StateTransition>',
    '                </AnimationState>',
    '                <AnimationState x="400" y="0" animationId="0:31" id="0:51">',
    '                    <StateTransition stateToId="0:50" duration="220" enableEarlyExit="true">',
    *cond("false"),
    '                    </StateTransition>',
    '                </AnimationState>',
    '                <AnyState x="640" y="-120"/>',
    '                <ExitState x="880" y="-120"/>',
    '            </StateMachineLayer>',
    '        </StateMachine>',
]

out = sm + anim("Idle", "0:30", 360, idle) + anim("Think", "0:31", 48, think) + [
    '    </Artboard>',
    '',
    '    <ViewModel defaultInstanceId="0:42" name="Avatar" id="0:40">',
    '        <ViewModelPropertyBoolean name="thinking" id="0:41"/>',
    '        <ViewModelInstance exports="true" name="Default" id="0:42">',
    '            <ViewModelInstanceBoolean propertyValue="false" viewModelPropertyId="0:41"/>',
    '        </ViewModelInstance>',
    '    </ViewModel>',
    '</Rive>',
]
open(sys.argv[1], "w").write("\n".join(out) + "\n")
