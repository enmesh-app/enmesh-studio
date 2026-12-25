# Third-party notices

## Original fork source

Enmesh Studio derives from [the original Hermes workflow](https://github.com/PermissionWest9850/hermes-kobra-s1) by PermissionWest9850. Retained or adapted documentation and pipeline code carry the original MIT copyright and permission notice in [LICENSE](LICENSE). New application code uses that license unless a file states another license. Keep the original notice with substantial copies of inherited files.

## SolidCraft and SolidCore

[SolidCraft](https://github.com/tangency-labs/solidcraft) (`solidcraft-cli`) and [SolidCore](https://github.com/tangency-labs/solidcore) (`solidcore`) provide pure-Rust CAD kernel execution and STEP support. `solidcraft` uses an MIT or Apache-2.0 license, and `solidcore` uses Apache-2.0. This repository invokes an operator-installed `solidcraft-cli` command over subprocess boundaries. It does not bundle SolidCraft binaries or source files. User model files remain under the terms chosen by their owner.

## OrcaSlicer

[OrcaSlicer](https://github.com/OrcaSlicer/OrcaSlicer) is an external slicer. Its source uses the AGPL-3.0 license. OrcaSlicer also states its interpretation of use behind a web server in its README. This repository calls an installed OrcaSlicer command and reads local preset data that the operator supplies. It does not include OrcaSlicer source, binaries, or stock preset files. Distributors must review the terms of the OrcaSlicer version that they install or bundle. [OrcaSlicer license](https://github.com/OrcaSlicer/OrcaSlicer/blob/482ea00a1b78f7656bd2b91ee817d3d88ae69642/LICENSE.txt) · [OrcaSlicer README license section](https://github.com/OrcaSlicer/OrcaSlicer/blob/482ea00a1b78f7656bd2b91ee817d3d88ae69642/README.md#license)

The preset browser reads vendor manifests and settings from an operator-installed catalog. It resolves selections and stores private copies with local slicing jobs. The browser and importer use original Enmesh code. The tests use synthetic preset data. Catalog names identify their respective upstream authors and vendors. Importing a preset does not grant redistribution rights. Review the upstream notices before publishing a profile, a catalog, or an image that includes them. [Catalog at v2.5.3](https://github.com/OrcaSlicer/OrcaSlicer/tree/v2.5.3/resources/profiles) · [Versioned license](https://github.com/OrcaSlicer/OrcaSlicer/blob/v2.5.3/LICENSE.txt) · [Upstream web-service notice](https://github.com/OrcaSlicer/OrcaSlicer/blob/v2.5.3/README.md#license)

## Container packages

The image uses [Wolfi packages](https://github.com/wolfi-dev/os).
Each package keeps its own license.
For each CPU architecture, the [release](https://github.com/enmesh-app/enmesh-studio/releases) includes a source archive and its SHA-256 checksum.
See `packages.txt` in the archive for package names, versions, source packages and licenses.
The archive includes the matching Wolfi source packages for GPL, LGPL and MPL components.
Python packages keep their license files in the image.

## OIDC Python dependencies

[Authlib](https://github.com/authlib/authlib) provides OIDC client and token validation functions. The OIDC installation uses Authlib 1.9.11 under the BSD 3-Clause license. [Authlib license at v1.9.11](https://github.com/authlib/authlib/blob/v1.9.11/LICENSE)

[Requests](https://github.com/psf/requests) provides HTTP requests for that client. The OIDC installation uses Requests 2.x under Apache License 2.0. [Requests license](https://github.com/psf/requests/blob/v2.32.4/LICENSE)

[joserfc](https://github.com/authlib/joserfc) verifies token signatures. Enmesh uses version 1.8.0 under the BSD 3-Clause license. [joserfc license](https://github.com/authlib/joserfc/blob/1.8.0/LICENSE)

## Product names

All third-party trademarks, registered trademarks, service marks, and logos are the property of their respective owners.
Enmesh uses these marks solely to identify products and services or describe compatibility.
Enmesh is an independent project.
The owners of these marks do not sponsor, endorse, or certify Enmesh and have no affiliation with the project.

The original repository name identifies the source of inherited work.

## Three-dimensional printer skill

Studio uses dimensions and fit guidance from [Gaming2Gamers/Skills](https://github.com/Gaming2Gamers/Skills/tree/0383491a9beb68d120168edf14cb40493bb26bd7/skills/three-d-printer).
The local catalog omits one record with zero dimensions.
Studio includes no third-party models or scripts from the skill.

```text
MIT License

Copyright (c) 2026 Gaming2Gamers / Shane Kelley

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Container runtime

The container image uses the official Python 3.12 slim image and its Debian base packages. Their licenses remain with those packages. The image excludes CAD binaries, slicers, and preset libraries.
