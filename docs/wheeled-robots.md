# Wheeled robots: SimReady_Metadata.mobile

proofmass-check runs STAND, DRIVE, STRAFE, TURN and STEER on an asset whose root layer describes its wheels.
The description is a dictionary in the root layer's `customLayerData`, at
`SimReady_Metadata` → `mobile`. Proofmass's build writes it. Any other maker can write it too.

Without this dictionary, proofmass-check treats a wheeled robot like any other asset: on the floor,
with DROP and the drive checks, and without the wheeled checks. When its joints look like wheels (no
limits, a near horizontal axis, a velocity drive), the run says so in a note, so that a pass is not read
as a pass of the wheeled checks. Wheels with no drive at all, as in LeKiwi's URDF, get a note too: the robot
needs a velocity drive on each driven wheel before `describe-wheels` can propose its description.

## A robot from another maker

`proofmass-check describe-wheels robot.usd` proposes the description from the USD, as JSON, and
`--write` writes it in `robot_mobile.usda` next to the robot. That layer sublayers the robot, whose
own files do not change: run the checks on it. The GUI's inspector shows the same proposal.

- A wheel is a revolute joint without limits, about an axis within about 17 deg of horizontal, and
  without a position drive (an arm's joint has one). It is driven when it has a velocity drive. Its
  radius and centre come from a cylinder about its joint axis that holds the colliders of the bodies
  it turns, rollers included. A joint of that kind on a body that a wheel turns is a roller, not a
  wheel.
- The side is the sign of the wheel's y. The spin is +1 when the joint axis points left (+Y): a
  positive speed then rolls the wheel toward +X.
- Two driven wheels make a differential robot, more make a skid-steer one. The radius, track and
  axle centre come from the driven wheels.
- Three or more driven wheels whose axes point different ways (more than about 25 deg apart) make an
  omni robot. A positive speed of a joint about the axis a rolls the robot along a × Z: that is each
  wheel's `roll`, with spin +1. The axle centre is the centre of the driven wheels, and the track is
  twice their mean distance from it. Check that each wheel has rollers: a wheel modelled as one body
  looks the same here, and STRAFE finds it.
- The proposal has no `max_acceleration`: the USD does not say how fast the wheel's controller
  changes its speed. Add it from the controller's settings, such as a servo's acceleration register.
- It is a proposal. Check that a positive speed of each wheel with spin +1 rolls the robot forward,
  and that the front faces +X: a wheel whose joint axis is the wrong way round gets spin -1 and
  looks right. A note says when the wheels do not stand on z = 0.
- An Ackermann robot is not proposed: its steering range and the sign of each steering joint must
  come from its maker. A steering joint is a revolute joint about a near vertical axis, with a position
  drive and a wheel below it. It can be ahead of the axle, as on a car, or ahead of and behind it, as on
  a robot that steers at four corners.

## Conventions

- The robot's front faces +X, left is +Y, up is +Z (ROS REP-103, as Isaac Sim's robots).
- The wheels stand on z = 0 in the file.
- Lengths in metres. Steering limits in degrees, as USD gives joint limits. Wheel speed limits in rad/s,
  wheel accelerations in rad/s².

## Fields

| Field | Type | Meaning |
|---|---|---|
| `drive` | string | `differential`, `skid_steer`, `ackermann` or `omni` |
| `radius` | float | mean radius of the driven wheels, m |
| `track` | float | distance between the left and the right driven wheels, m. Omni: twice the mean distance of the driven wheels from `axle_center` |
| `axle_center` | [x, y] | centre of the driven axle, m (omni: of the driven wheels; Ackermann: of the axle whose wheels do not steer). The robot turns about this point. An Ackermann robot turns about a centre on the line across the robot (along Y) through it. |
| `wheels` | dictionary | one entry per wheel joint, by joint name (below). For joints that have the same name in the file, the name with the prims above it, such as `left/wheel_joint` ([spec, section 2](spec.md)) |
| `steering` | dictionary | Ackermann only: one entry per steering joint, by joint name (below) |
| `wheelbase` | float | optional, Ackermann with steering at the front only: from the driven axle to the steering joints along X, m. Isaac Sim's Ackermann controller takes it; the checks do not read it |
| `front_track` | float | optional, as `wheelbase`: distance between the two steering joints, m |
| `max_slope` | float | optional: the steepest slope the robot is rated to hold braked and to climb, degrees, more than 0 and less than 90. SLOPE (`run --scenarios`, [spec.md](spec.md), section 7) judges the robot against it; without it, SLOPE only measures |

A wheel:

| Field | Type | Meaning |
|---|---|---|
| `side` | string | `left`, `right` or `centre` |
| `driven` | bool | true when its joint has a velocity drive |
| `radius` | float | m |
| `spin` | +1 or −1 | the sign of the joint speed that rolls the robot forward (along `roll`, when given) |
| `center` | [x, y, z] | centre of the wheel in the file, m |
| `max_speed` | float | optional: the joint's speed limit, rad/s |
| `max_acceleration` | float | optional: the fastest the wheel's controller changes the wheel's speed, rad/s², more than 0. The drive checks and SLOPE then ramp the wheel's speed up at this rate, as the controller does ([spec.md](spec.md), section 4.2). A USD drive cannot say it. Without it, the wheel gets its speed at once |
| `roll` | [x, y] | optional, for an omni wheel: the direction in which the joint speed of sign `spin` rolls the robot. Forward, [1, 0], when not given |

A steering joint (a revolute joint about Z with a wheel below it). Each one must be ahead of or behind
`axle_center`, by more than 1 mm, and have straight ahead (0) between its limits; otherwise the run stops
and says why:

| Field | Type | Meaning |
|---|---|---|
| `side` | string | `left` or `right` |
| `x`, `y` | float | position of the joint, m |
| `sign` | +1 or −1 | +1 when a positive angle turns the wheel left |
| `lower`, `upper` | float | the joint's limits, degrees |

## Example

```usda
#usda 1.0
(
    customLayerData = {
        dictionary SimReady_Metadata = {
            dictionary mobile = {
                string drive = "differential"
                double radius = 0.1
                double track = 0.4
                double[] axle_center = [0, 0]
                dictionary wheels = {
                    dictionary left_wheel_joint = {
                        string side = "left"
                        bool driven = 1
                        double radius = 0.1
                        int spin = 1
                        double[] center = [0, 0.2, 0.1]
                    }
                    dictionary right_wheel_joint = {
                        string side = "right"
                        bool driven = 1
                        double radius = 0.1
                        int spin = 1
                        double[] center = [0, -0.2, 0.1]
                    }
                }
            }
        }
    }
    defaultPrim = "rover"
)
```
