# Changelog

## 0.4.3 (2026-12-14)

- Add a connect timeout to `ZmqDealerClient` so that it doesn't stall for up up to two minutes if the first connect attempt is lost

## 0.4.2 (2026-12-09)

- Build with the setuptools helpers from `mujinbuildcommon` instead of importing them through `mujincommon`, which is often not installed yet when this package builds. The build then fell back to plain setuptools without saying so. Under jhbuild a missing `mujinbuildcommon` is now a build error; other builds still fall back to plain setuptools.

## 0.4.1 (2026-12-02)

- Fix `ZmqSocketPool` and `ZmqDealerClient` wedging their whole ZMQ context when a peer disconnects while a socket is being closed: stop the socket monitor before closing its reader.
- Fix the same wedge after 2000 unread disconnects, for example while a socket sits idle and its peer keeps accepting and dropping connections: the socket monitor's event queue no longer has a limit. Unread events take memory until the socket is used or closed; a socket that waits unused in a `ZmqSocketPool` has its events discarded each time the pool is used.
- Add `ZmqSocketPool.ConsumeDisconnectEvents()`. `HasPeerDisconnected()` is deprecated: it reads and discards the queued events, which its name does not say. It still works and emits a `DeprecationWarning`.

## 0.4.0 (2026-11-17)

- Add `ZmqDealerClient`, a DEALER-based client that can have any number of requests outstanding at once, with a thread-safe `Interrupt()` to wake the owning thread.

## 0.3.13 (2026-10-06)

- Log a warning when handling a subscription message takes longer than `threadInterval + 0.5` seconds.

## 0.3.12 (2026-09-04)

- Raise `ConnectionLostError` instead of waiting forever when the server disconnects while a response is pending.

## 0.3.11 (2026-06-19)

- Replace native json package with msgspec for decoding

## 0.3.10 (2025-12-18)

- Handle poller returning a file descriptor.

## 0.3.9 (2025-07-24)

- Made the `_ReleaseSocket` function into public function `ReleaseSocket` so that user can call it.

## 0.3.8 (2025-02-13)

- Fix race condition: use threadInterval by copy as it can be modified any moment.

## 0.3.7 (2024-06-02)

- Allow finishStatus/finishMessage to be specified for task StopX commands.

## 0.3.6 (2024-04-30)

- rename to "StartValidatePackFormation" to be more consistent with the threading model.

## 0.3.5 (2024-04-30)

- remove systemState from StartSingleSKUPackFormationComputation

## 0.3.4 (2024-04-01)

### Changes

- Pass controller url, username, and password in userinfo.

## 0.3.3 (2024-03-29)

### Changes

- Add support for async command call for specific functions in `PackingPlanningClient`

## 0.3.2 (2024-02-28)

### Changes

- Add master functions TerminateSlaves, CancelSlaves, Quit

## 0.3.2 (2024-03-11)

### Changes

- Add `ValidatePackFormation` function.

## 0.3.1 (2024-02-28)

### Changes

- Moved GetPackItemPoseInWorld from BinpickingPlanningClient to RealtimeRobotPlanningClient.

## 0.3.0 (2024-02-24)

### Changes

- Add support for async command call.

## 0.1.6 (2023-06-09)

### Changes

- Fix `SetLogLevel` call in planningclient

## 0.1.5 (2023-05-04)

### Changes

- Add `GetPublishedServerState` and `GetPublishedTaskState` functions.

## 0.1.4 (2023-04-06)

### Changes

- Add `ZmqSubscriber`

## 0.1.3 (2023-03-04)

### Changes

- Add `HasDetectionObstacles` function.

## 0.1.2 (2023-02-21)

### Changes

- Add `GetLinkParentInfo` function.

## 0.1.1 (2023-01-30)

### Changes

- Use sensor selections in calibration.

## 0.1.0 (2022-11-17)

### Changes

- Port from mujincontrollerclientpy
