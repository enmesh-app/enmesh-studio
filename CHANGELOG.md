# Changelog

## [0.1.6](https://github.com/enmesh-app/enmesh-studio/compare/v0.1.5...v0.1.6) (2026-12-25)


### Features

* **studio:** open Hub without leaving an unfinished design ([#83](https://github.com/enmesh-app/enmesh-studio/issues/83)) ([7a7cd8a](https://github.com/enmesh-app/enmesh-studio/commit/7a7cd8abdf43573c01dff9c454dcecbe64995b7b))


### Bug Fixes

* **container:** harden Studio on Wolfi and verify both release images ([#88](https://github.com/enmesh-app/enmesh-studio/issues/88)) ([32a9d5a](https://github.com/enmesh-app/enmesh-studio/commit/32a9d5a5963152e4801256f49be5ab294a47c4c2))

## [0.1.5](https://github.com/enmesh-app/enmesh-studio/compare/v0.1.4...v0.1.5) (2026-12-21)


### Bug Fixes

* **container:** refresh the Studio runtime and security updates ([#84](https://github.com/enmesh-app/enmesh-studio/issues/84)) ([20b27e6](https://github.com/enmesh-app/enmesh-studio/commit/20b27e63e01c60dd7da0c732be7fe799e8e3e20c))

## [0.1.4](https://github.com/enmesh-app/enmesh-studio/compare/v0.1.3...v0.1.4) (2026-12-16)


### Features

* **cad:** review a dimension draft before saving a revision ([#71](https://github.com/enmesh-app/enmesh-studio/issues/71)) ([5d9d186](https://github.com/enmesh-app/enmesh-studio/commit/5d9d18667989b2da3d4170eef389f46cf0a1841c)), refs [#68](https://github.com/enmesh-app/enmesh-studio/issues/68)
* **cad:** review measurement matches before editing a template ([#79](https://github.com/enmesh-app/enmesh-studio/issues/79)) ([53e5452](https://github.com/enmesh-app/enmesh-studio/commit/53e5452724823531484c366d3304123761f7bfd3)), refs [#76](https://github.com/enmesh-app/enmesh-studio/issues/76)
* **cad:** size mechanical templates from hole spacing and margins ([#78](https://github.com/enmesh-app/enmesh-studio/issues/78)) ([dd61ec5](https://github.com/enmesh-app/enmesh-studio/commit/dd61ec50a2cd0a5ba821239c469f842f6967f4c7)), refs [#75](https://github.com/enmesh-app/enmesh-studio/issues/75)
* **studio:** recover unsaved sketches after a reload or project switch ([#80](https://github.com/enmesh-app/enmesh-studio/issues/80)) ([875c7c3](https://github.com/enmesh-app/enmesh-studio/commit/875c7c344266ba27bb9c75f58a3d1b3666b5a2fc)), refs [#62](https://github.com/enmesh-app/enmesh-studio/issues/62)
* **studio:** send a verified slice review to Hub ([#81](https://github.com/enmesh-app/enmesh-studio/issues/81)) ([ea57f21](https://github.com/enmesh-app/enmesh-studio/commit/ea57f21023e59e465dbbb8b53a91484febc79393)), refs [#63](https://github.com/enmesh-app/enmesh-studio/issues/63)


### Bug Fixes

* **cad:** preserve named dimensions in assisted edits and check live providers ([#69](https://github.com/enmesh-app/enmesh-studio/issues/69)) ([62316e6](https://github.com/enmesh-app/enmesh-studio/commit/62316e6a0fe9f855d04b4296776fc6127aa90958)), refs [#67](https://github.com/enmesh-app/enmesh-studio/issues/67)
* **cad:** verify maker targets and keep preview timeouts from blocking saves ([#77](https://github.com/enmesh-app/enmesh-studio/issues/77)) ([d693385](https://github.com/enmesh-app/enmesh-studio/commit/d6933853b0b42567f76b7251734813ba6a07ea83)), refs [#73](https://github.com/enmesh-app/enmesh-studio/issues/73) [#74](https://github.com/enmesh-app/enmesh-studio/issues/74)
* **ui:** simplify revision controls below the model preview ([#72](https://github.com/enmesh-app/enmesh-studio/issues/72)) ([3bd4b92](https://github.com/enmesh-app/enmesh-studio/commit/3bd4b922d13e711ab379713bd6b4f8098043d3ef))

## [0.1.3](https://github.com/enmesh-app/enmesh-studio/compare/v0.1.2...v0.1.3) (2026-12-15)


### Features

* **studio:** run Studio in a container and return CAD edits in the browser ([#65](https://github.com/enmesh-app/enmesh-studio/issues/65)) ([ba85182](https://github.com/enmesh-app/enmesh-studio/commit/ba851826ac1b27cd1c060796104cb3b8234ae06f))


### Documentation

* lead the Studio README with a mounting plate quick start ([#60](https://github.com/enmesh-app/enmesh-studio/issues/60)) ([3f9774b](https://github.com/enmesh-app/enmesh-studio/commit/3f9774bbf3e9f314c2a893406df2220b9a6ee064))
* **studio:** describe decision models by task and clarify trademark ownership ([#61](https://github.com/enmesh-app/enmesh-studio/issues/61)) ([d9b0d01](https://github.com/enmesh-app/enmesh-studio/commit/d9b0d01108702a6107ecbefb19b7b3647fdb03d6))
* **studio:** explain design workflows and printer compatibility ([#58](https://github.com/enmesh-app/enmesh-studio/issues/58)) ([a71737a](https://github.com/enmesh-app/enmesh-studio/commit/a71737a07d6eba275f2d0699b06929452e41a7fa))

## [0.1.2](https://github.com/enmesh-app/enmesh-studio/compare/v0.1.1...v0.1.2) (2026-12-13)


### Features

* **cad:** adapt saved solids and preserve independent hardware variants ([#48](https://github.com/enmesh-app/enmesh-studio/issues/48)) ([1f4cc30](https://github.com/enmesh-app/enmesh-studio/commit/1f4cc303f8f22c1ba10aa674c7657bc7e581a2ed))
* **cad:** build and revise parametric parts without AI ([#41](https://github.com/enmesh-app/enmesh-studio/issues/41)) ([c39e907](https://github.com/enmesh-app/enmesh-studio/commit/c39e907db8d0e11de1675b8ac7f85a46c181739f))
* **cad:** classify SolidCraft step errors before optional Jev review ([#30](https://github.com/enmesh-app/enmesh-studio/issues/30)) ([a032b02](https://github.com/enmesh-app/enmesh-studio/commit/a032b029ee973163d5cc8c0934e753bede371ff6))
* **cad:** edit and measure live solid previews before saving ([#46](https://github.com/enmesh-app/enmesh-studio/issues/46)) ([482470b](https://github.com/enmesh-app/enmesh-studio/commit/482470b2fa3ac8d6be1623160b4e1a3143502c7e))
* **cad:** link sketch dimensions and add mechanical operations ([#47](https://github.com/enmesh-app/enmesh-studio/issues/47)) ([b9bc291](https://github.com/enmesh-app/enmesh-studio/commit/b9bc291efcc7ef86e536090ac5dbc29ebfbdf971))
* **cad:** review fit and export revision-bound slice outcomes ([#49](https://github.com/enmesh-app/enmesh-studio/issues/49)) ([3cf6619](https://github.com/enmesh-app/enmesh-studio/commit/3cf6619a9c0dcb6a0979f64e4e46783e824af94a))
* **cad:** slice selected assembly bodies and audit external MCP calls ([#33](https://github.com/enmesh-app/enmesh-studio/issues/33)) ([0513e8e](https://github.com/enmesh-app/enmesh-studio/commit/0513e8ef443d249e45968b0dd86c359b019db9ac))
* **cad:** support interchangeable vision providers in Studio ([#32](https://github.com/enmesh-app/enmesh-studio/issues/32)) ([6d17115](https://github.com/enmesh-app/enmesh-studio/commit/6d17115e66e9705811d9cf7c4943bf208489214a))
* **studio:** match Hub model views and mark selected assembly bodies ([#35](https://github.com/enmesh-app/enmesh-studio/issues/35)) ([c1e200a](https://github.com/enmesh-app/enmesh-studio/commit/c1e200a6351cd2ed678963236c56fe462e92b139))
* **studio:** package the local workbench and recover desktop edits ([#54](https://github.com/enmesh-app/enmesh-studio/issues/54)) ([425e85d](https://github.com/enmesh-app/enmesh-studio/commit/425e85d99113e0f93c6ba3d6b0c8ad53d9bbcf72))
* **web:** choose a local slicer or review desktop G-code ([#51](https://github.com/enmesh-app/enmesh-studio/issues/51)) ([07dce59](https://github.com/enmesh-app/enmesh-studio/commit/07dce599637d838bdb2b9bbeeb4efd0bccbb505a))

## [0.1.1](https://github.com/enmesh-app/enmesh-studio/compare/v0.1.0...v0.1.1) (2026-12-07)


### Features

* **cad:** add opt-in TypeSafe Jev visual review gate ([#26](https://github.com/enmesh-app/enmesh-studio/issues/26)) ([68457ce](https://github.com/enmesh-app/enmesh-studio/commit/68457ce16d07fe3ab100c83005ba9d1f252e9e7a))
* **cad:** replace FreeCAD engine with SolidCraft (solidcore) ([#28](https://github.com/enmesh-app/enmesh-studio/issues/28)) ([f7ab8e7](https://github.com/enmesh-app/enmesh-studio/commit/f7ab8e786c0fa252586d808ac9f324e5be4317a8))
* **hub:** add native Enmesh Hub revision ingest client and Docker Compose guide ([#29](https://github.com/enmesh-app/enmesh-studio/issues/29)) ([b7bbe5c](https://github.com/enmesh-app/enmesh-studio/commit/b7bbe5c0dbc26aa93b38b38e46611f76f54c8193))


### Documentation

* align Enmesh Studio README, AGENTS.md, governance, and release workflow with Enmesh suite ([#15](https://github.com/enmesh-app/enmesh-studio/issues/15)) ([504085f](https://github.com/enmesh-app/enmesh-studio/commit/504085f65170491e3a5e457c373720bb00292a0a))
* streamline documentation and align with Simple English standard ([#23](https://github.com/enmesh-app/enmesh-studio/issues/23)) ([8b0cce4](https://github.com/enmesh-app/enmesh-studio/commit/8b0cce46b3d9abde40645a69afa35a52664a8739))
* streamline README for quickstart and move reference guides into docs/ ([#17](https://github.com/enmesh-app/enmesh-studio/issues/17)) ([180300d](https://github.com/enmesh-app/enmesh-studio/commit/180300d9b7576d9f3b1e5a1f288d3b794f6201b9))
