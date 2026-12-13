set -eu
python -m PyInstaller --noconfirm --clean --onedir --name Enmesh-Studio --paths . \
  --add-data "$PWD/workbench/static:workbench/static" --specpath build packaging/launch.py
cp LICENSE THIRD_PARTY_NOTICES.md dist/Enmesh-Studio/
python - <<'LICENSES'
import importlib.metadata, pathlib, shutil, sysconfig
dest = pathlib.Path('dist/Enmesh-Studio')
shutil.copyfile(pathlib.Path(sysconfig.get_path('stdlib')) / 'LICENSE.txt', dest / 'Python-LICENSE.txt')
package = importlib.metadata.distribution('PyInstaller')
notice = next(entry for entry in package.files if entry.name == 'COPYING.txt')
shutil.copyfile(package.locate_file(notice), dest / 'PyInstaller-COPYING.txt')
LICENSES
dist/Enmesh-Studio/Enmesh-Studio --smoke-test --data-dir "$(mktemp -d)"
tar -C dist -czf "Enmesh-Studio-$(uname -s)-$(uname -m).tar.gz" Enmesh-Studio
