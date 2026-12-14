# Changelog

## [1.1.0](https://github.com/andinaufal120/niscala-api/compare/v1.0.0...v1.1.0) (2026-12-14)


### Features

* include context in the authorized installment review queue ([3679f36](https://github.com/andinaufal120/niscala-api/commit/3679f36e68fca6dd60897a3b29ac88ce5a3ce2a7))
* integrate complaint workflow changes ([ee3cc86](https://github.com/andinaufal120/niscala-api/commit/ee3cc86675e955b9e326ce1abd223efaf88efc6e))
* integrate installment review context ([1286025](https://github.com/andinaufal120/niscala-api/commit/128602581d0dc71759097fbf632c60bf683369f4))
* integrate optional property address verification ([0c53e62](https://github.com/andinaufal120/niscala-api/commit/0c53e62149d4b6cd66f3ca37ef537682bd2d2979))
* integrate the Niscala evaluation follow-up ([26732e8](https://github.com/andinaufal120/niscala-api/commit/26732e8ea9c26ecf9b508b32fc7da6c7f162e7a6))
* support editable and withdrawable complaints and reopen actions ([2154e6c](https://github.com/andinaufal120/niscala-api/commit/2154e6caa6d3398b2fdb72fd0ab986645f1d3650))
* verify property addresses with optional map search ([86d03d7](https://github.com/andinaufal120/niscala-api/commit/86d03d79b8d72e42af92af550382c90792583d17))


### Bug Fixes

* accept international Indonesian mobile numbers ([d9d08ff](https://github.com/andinaufal120/niscala-api/commit/d9d08ffb491cc8aaa1705eb5c0e344bbbb070b43))
* disable public API documentation in production ([0b404f6](https://github.com/andinaufal120/niscala-api/commit/0b404f623d54369dd96fe11bec3a92b6e353d21c))
* integrate API documentation production settings ([0ff0cd2](https://github.com/andinaufal120/niscala-api/commit/0ff0cd2b002d3d7170bc1fff92447198fc94d9dc))
* integrate first bills on lease saves ([7ae6db5](https://github.com/andinaufal120/niscala-api/commit/7ae6db5742e90d51a2e3f203d801136308ff40ec))
* integrate international Indonesian mobile numbers ([26760b0](https://github.com/andinaufal120/niscala-api/commit/26760b03becfc7294278a4d8750d0bfc63e612de))
* integrate invitation preview privacy ([ede1f13](https://github.com/andinaufal120/niscala-api/commit/ede1f13e8c280995738aba8ab30548cc79454ba6))
* integrate password reset delivery cooldown ([e5bbab2](https://github.com/andinaufal120/niscala-api/commit/e5bbab232b5f43cd63f9601e36804f2b7b55f390))
* isolate first-bill notification failures from lease saves ([5b6d66c](https://github.com/andinaufal120/niscala-api/commit/5b6d66c3274a636c9cef324bde90c83011dd19cc))
* issue the first current-period bill on lease save ([717cf05](https://github.com/andinaufal120/niscala-api/commit/717cf056b814e236a4e77bd25086c3cd0756b560))
* limit password reset email delivery per account ([f27cedb](https://github.com/andinaufal120/niscala-api/commit/f27cedbedd367d68dd512829190175dfea59c51f))
* withhold details from invalid invitation previews ([4aa66c9](https://github.com/andinaufal120/niscala-api/commit/4aa66c9400c2975d7f0f2260710d68173d92b020))

## [1.0.0](https://github.com/andinaufal120/niscala-api/compare/v0.7.0...v1.0.0) (2026-12-10)


### Features

* support rent installment plans (NKMA-131) ([72d71d7](https://github.com/andinaufal120/niscala-api/commit/72d71d7d9bce8e55b98b71c8a5356d8d59d54f4f))

## [0.7.0](https://github.com/andinaufal120/niscala-api/compare/v0.6.0...v0.7.0) (2026-11-22)


### Features

* choose a subscription plan and schedule downgrades (NKMA-77) ([#92](https://github.com/andinaufal120/niscala-api/issues/92)) ([7bfe2a5](https://github.com/andinaufal120/niscala-api/commit/7bfe2a5d8b5ee819344e0f69267a51f09a51bfe1))
* declare error codes in the OpenAPI document (NKMA-116) ([#98](https://github.com/andinaufal120/niscala-api/issues/98)) ([7d59ddb](https://github.com/andinaufal120/niscala-api/commit/7d59ddb3c4396ff45f14cbe188df11d91bc487eb))
* detect conflicting writes with a record version (NKMA-117) ([#99](https://github.com/andinaufal120/niscala-api/issues/99)) ([229697c](https://github.com/andinaufal120/niscala-api/commit/229697cc8778a26416aa3f1f7dc9e240f0ca62d0))
* generate rent bills in the daily job (NKMA-115) ([#97](https://github.com/andinaufal120/niscala-api/issues/97)) ([9da84d9](https://github.com/andinaufal120/niscala-api/commit/9da84d94649bf69a4d2a86f1855846c64aadb405))
* let users delete their own account (NKMA-121) ([#113](https://github.com/andinaufal120/niscala-api/issues/113)) ([c20c8d8](https://github.com/andinaufal120/niscala-api/commit/c20c8d84305e531627c1329a5e2648338dd71d44))
* pay for a subscription through Google Play (NKMA-78) ([#94](https://github.com/andinaufal120/niscala-api/issues/94)) ([ad5ac1b](https://github.com/andinaufal120/niscala-api/commit/ad5ac1b3329bfc3138cff0ad5b7e40e54a847f13))
* purge a deleted Owner's data after 90 days (NKMA-122) ([#114](https://github.com/andinaufal120/niscala-api/issues/114)) ([d37811a](https://github.com/andinaufal120/niscala-api/commit/d37811a49dd07ca5ec17bb518795c33de11d41fc))
* send emails through Resend (NKMA-119) ([#110](https://github.com/andinaufal120/niscala-api/issues/110)) ([122cef4](https://github.com/andinaufal120/niscala-api/commit/122cef4c3c0a9374285379fe329d058167be2319))
* serve the files that open links in the Android app (NKMA-118) ([#100](https://github.com/andinaufal120/niscala-api/issues/100)) ([7460230](https://github.com/andinaufal120/niscala-api/commit/7460230ebea43cd2df7cfca14d6fa246f87e1047))


### Documentation

* diagram the external integration flows ([#112](https://github.com/andinaufal120/niscala-api/issues/112)) ([cd571d5](https://github.com/andinaufal120/niscala-api/commit/cd571d5d1b90d43b5ea4dcd7429f9415db5a8be9))
* map the use cases to their tests ([#108](https://github.com/andinaufal120/niscala-api/issues/108)) ([dd60622](https://github.com/andinaufal120/niscala-api/commit/dd60622f6fb5926b61a2f0661b234fb4d8722957))
* remove stale not-built notes (NKMA-120) ([#111](https://github.com/andinaufal120/niscala-api/issues/111)) ([50d2110](https://github.com/andinaufal120/niscala-api/commit/50d2110cf79d351a693ae217785dd1d3963cea50))
* settle the complaint category list ([#96](https://github.com/andinaufal120/niscala-api/issues/96)) ([f720edf](https://github.com/andinaufal120/niscala-api/commit/f720edfa5fb39eb102a5323196f2c819f582649a))
