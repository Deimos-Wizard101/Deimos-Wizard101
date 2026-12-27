{
  description = "Deimos - Wizard101 automation tool";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";
    flake-utils.url = "github:numtide/flake-utils";
    # zhol is the native memory backend (/proc on Linux, Mach on macOS). It lives
    # outside this repo and is not on PyPI, so it is built from source here.
    zhol-src = {
      url = "github:Slackaduts/zhol";
      flake = false;
    };
  };

  outputs = { self, nixpkgs, flake-utils, zhol-src }:
    flake-utils.lib.eachDefaultSystem (system:
      let
        pkgs = import nixpkgs { inherit system; };
        python = pkgs.python313;
        py = python.pkgs;
        inherit (pkgs.stdenv.hostPlatform) isLinux isDarwin;
        linuxTools = pkgs.lib.optionals isLinux [ pkgs.xdotool pkgs.util-linux ];

        # ---- PyPI packages missing from nixpkgs -------------------------------
        # Taken as wheels rather than built from source: katsuba and iced-x86 are
        # Rust extensions published as abi3 platform wheels, so a source build
        # would mean vendoring two more cargo trees for no gain.
        wheel = { pname, version, url, hash, deps ? [ ], abi3 ? false }:
          py.buildPythonPackage {
            inherit pname version;
            format = "wheel";
            src = pkgs.fetchurl { inherit url hash; };
            propagatedBuildInputs = deps;
            nativeBuildInputs = pkgs.lib.optionals (abi3 && isLinux) [ pkgs.autoPatchelfHook ];
            buildInputs = pkgs.lib.optionals (abi3 && isLinux) [ pkgs.stdenv.cc.cc.lib ];
            # The wheels ship no tests and import fine; pythonImportsCheck is the
            # real gate (it catches a broken autoPatchelf).
            doCheck = false;
            # Upstream upper bounds (e.g. memobj's regex<2025) exclude the regex
            # nixpkgs ships; the APIs these use -- regex.finditer/escape -- have
            # been stable across those releases. pythonImportsCheck is the real
            # gate here: it catches both a broken autoPatchelf and a genuine
            # incompatibility at import time.
            dontCheckRuntimeDeps = true;
            pythonImportsCheck = [ (builtins.replaceStrings [ "-" ] [ "_" ] pname) ];
          };

        katsuba = wheel ({
          pname = "katsuba";
          version = "0.7.3";
          abi3 = true;
        } // {
          x86_64-linux = {
            url = "https://files.pythonhosted.org/packages/1f/ab/43fc0cef6a46ee85109e3b3a900ab65f09a79069b75dbccc0d13c354e8c8/katsuba-0.7.3-cp312-abi3-manylinux_2_28_x86_64.whl";
            hash = "sha256-5NtPsgLoOOnm9gKxbjrN38hwTte4FL5genWbLUVkKdg=";
          };
          aarch64-linux = {
            url = "https://files.pythonhosted.org/packages/10/58/32d2a6980e9c50824267f8905075ce51230d33707e455f6d8c278ce014ef/katsuba-0.7.3-cp312-abi3-manylinux_2_28_aarch64.whl";
            hash = "sha256-D82wVlrE0gPdzgtjiVEqeIxRmaFvyVNH968C3v+Osw8=";
          };
          aarch64-darwin = {
            url = "https://files.pythonhosted.org/packages/a7/d5/85e2af03ebb73ff3933bc7097d8f9802b7c358a5833ac8ba8e8194fcbcae/katsuba-0.7.3-cp312-abi3-macosx_11_0_arm64.whl";
            hash = "sha256-bGBzilIIoADWvAAzbrJffjwaRgEmH8gtw5lXRUgBZrQ=";
          };
        }.${system});

        iced-x86 = wheel ({
          pname = "iced-x86";
          version = "1.22.0";
          abi3 = true;
        } // {
          x86_64-linux = {
            url = "https://files.pythonhosted.org/packages/e5/0e/f11b276ce18eebcd91d943dda557026b53049a7f08470254508aee50f949/iced_x86-1.22.0-cp311-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl";
            hash = "sha256-ULWFs2nNP/ZTn30C+kM3YFlIH6zud+s0pTB6P1+e2mI=";
          };
          aarch64-linux = {
            url = "https://files.pythonhosted.org/packages/19/b5/4a3b8a8ce8c0dde2e549c7e93c8c6636dd114db429e90d02895861a46491/iced_x86-1.22.0-cp311-abi3-manylinux2014_aarch64.manylinux_2_17_aarch64.whl";
            hash = "sha256-YkylS5LqhFQSeHGeNaveDyeoCTklkjp67GtXaXjjPx0=";
          };
          aarch64-darwin = {
            url = "https://files.pythonhosted.org/packages/88/1c/bd9d4f44c6cf57373918f88bd9005f65331f779275748811cbb9c6e0ee34/iced_x86-1.22.0-cp311-abi3-macosx_11_0_universal2.whl";
            hash = "sha256-7/H9Lq+ljwQ+yknI5vVxSOlwhFOYsR9tNnZxB07Hvic=";
          };
        }.${system});

        # 0.14.1, not the newer 0.17: wiztype pins memobj==0.14.1, and this is
        # the combination the working dev environment runs. (0.14.1 has no
        # LinuxProcess, so wiztype cannot attach on Linux -- see README notes on
        # type-dump generation.)
        memobj = wheel {
          pname = "memobj";
          version = "0.14.1";
          url = "https://files.pythonhosted.org/packages/2b/a4/706815c7b3fac074992757589429dd30942bdbff058a4cea0943bf7cf4a7/memobj-0.14.1-py3-none-any.whl";
          hash = "sha256-lZAhTaZKhmnGomnFfY2ndU0Th25D2csWYHZgjx7icPo=";
          deps = [ py.regex iced-x86 ];
        };

        wiztype = wheel {
          pname = "wiztype";
          version = "0.1.14";
          url = "https://files.pythonhosted.org/packages/b5/1b/02da6d5b603155ed3ab56a09fe01fbebd25575b30b94f2beb78e337d59e1/wiztype-0.1.14-py3-none-any.whl";
          hash = "sha256-gWO+vwZXHz+Rbb2KBwXqd9a7wu8p6qYjxWfT5+k3yTg=";
          deps = [ py.click memobj iced-x86 ];
        };

        # ---- native pyo3 extensions ------------------------------------------
        # Each builds a cdylib that Python imports as <name>.so. All three commit
        # a Cargo.lock, so cargoLock.lockFile avoids a vendor hash entirely.
        # toPythonModule marks the derivation as a Python module so
        # python.withPackages picks it up; a plain stdenv build is ignored and
        # the extension ends up missing from the environment.
        pyo3Ext = { pname, version, src, features ? [ ] }:
          py.toPythonModule (pkgs.rustPlatform.buildRustPackage {
            inherit pname version src;
            cargoLock.lockFile = "${src}/Cargo.lock";
            # pyo3's build script probes for an interpreter; without one the
            # build fails with "no Python 3.x interpreter found". (zhol escapes
            # this via its abi3-py38 feature, kinif/wizlaunch do not.)
            nativeBuildInputs = [ python ];
            PYO3_PYTHON = "${python}/bin/python3";
            buildFeatures = features;
            # The crates are libraries; there are no bins and no tests to run.
            doCheck = false;
            buildPhase = ''
              runHook preBuild
              cargo build --release --lib --offline \
                ${pkgs.lib.optionalString (features != [ ])
                  "--features ${pkgs.lib.concatStringsSep "," features}"}
              runHook postBuild
            '';
            installPhase = ''
              runHook preInstall
              # cargo puts the cdylib in target/release or target/<triple>/release
              # depending on whether a target was specified; find it either way.
              so=$(find target -type f -name 'lib${pname}${pkgs.stdenv.hostPlatform.extensions.sharedLibrary}' | head -1)
              [ -n "$so" ] || { echo "${pname} shared library not found under target/"; exit 1; }
              install -Dm755 "$so" $out/${python.sitePackages}/${pname}.so
              runHook postInstall
            '';
          });

        zhol = pyo3Ext {
          pname = "zhol";
          version = "1.0.0";
          # A path: override copies the checkout as is, and installPhase could pick
          # up a stale library from its target/.
          src = pkgs.lib.cleanSourceWith {
            src = zhol-src;
            filter = path: _: path != "${zhol-src}/target";
          };
          features = [ "python" ];
        };
        kinif = pyo3Ext {
          pname = "kinif";
          version = "0.1.0";
          src = ./libs/kinif;
        };
        wizlaunch = pyo3Ext {
          pname = "wizlaunch";
          version = "0.1.0";
          src = ./libs/wizlaunch;
        };

        # The "verify/patch before launch" patcher; src/wizpatch_runner.py runs it.
        wizpatch = pkgs.rustPlatform.buildRustPackage {
          pname = "wizpatch";
          version = "1.0.0";
          src = ./libs/wizpatch;
          cargoLock.lockFile = ./libs/wizpatch/Cargo.lock;
        };

        # ---- in-repo Python libraries ----------------------------------------
        wizwalker = py.buildPythonPackage {
          pname = "wizwalker";
          version = "0.1.0";
          format = "pyproject";
          src = ./libs/wizwalker;
          nativeBuildInputs = [ py.hatchling ];
          propagatedBuildInputs = with py; [
            loguru
            aiofiles
            appdirs
            click
            click-default-group
            janus
            pefile
            regex
          ];
          doCheck = false;
          # pymem is Windows-only; on Linux src/linux_backend/pymem shims it over
          # zhol, and that directory is added to the path by the wrapper below.
          pythonRemoveDeps = [ "pymem" ];
          dontCheckRuntimeDeps = true;
        };

        # Pirate101's wizwalker-equivalent. Standalone by design: it sits on
        # zhol directly and never imports wizwalker.
        piratepacer = py.buildPythonPackage {
          pname = "piratepacer";
          version = "0.1.0";
          format = "pyproject";
          src = ./libs/piratepacer;
          nativeBuildInputs = [ py.hatchling ];
          propagatedBuildInputs = [ py.loguru ];
          doCheck = false;
          dontCheckRuntimeDeps = true;
        };

        wizsprinter = py.buildPythonPackage {
          pname = "wizsprinter";
          version = "0.1.0";
          format = "pyproject";
          src = ./libs/wizsprinter;
          nativeBuildInputs = [ py.hatchling ];
          propagatedBuildInputs = [ wizwalker py.lark ];
          doCheck = false;
          dontCheckRuntimeDeps = true;
        };

        pythonDeps = with py; [
          loguru
          pypresence
          pyperclip
          pyqt6
          cryptography
          pyyaml
          requests
          thefuzz
          numpy
          shapely
          keystone-engine
        ] ++ pkgs.lib.optionals isLinux [ py.evdev ]
          ++ pkgs.lib.optionals isDarwin [
            py.pyobjc-framework-Cocoa
            py.pyobjc-framework-Quartz
            py.pyobjc-framework-ApplicationServices
          ]
          ++ [ katsuba wiztype wizwalker wizsprinter piratepacer zhol kinif wizlaunch ];

        pythonEnv = python.withPackages (_: pythonDeps);

        # The entitlement must belong to the interpreter host itself; wrapping
        # an unsigned Python process would lose permission to attach to Wine.
        macosLauncher = pkgs.rustPlatform.buildRustPackage {
          pname = "deimos-launcher";
          version = "0.1.0";
          src = pkgs.lib.cleanSource ./scripts/macos/launcher;
          cargoLock.lockFile = ./scripts/macos/launcher/Cargo.lock;
          nativeBuildInputs = [ python ];
          PYO3_PYTHON = "${python}/bin/python3";
          doCheck = false;
          # Nix's automatic post-fixup signer replaces even valid signatures,
          # discarding the debugger entitlement we need on the interpreter host.
          darwinDontCodeSign = true;
          postFixup = ''
            /usr/bin/codesign --force --sign - \
              --entitlements $src/launcher.entitlements $out/bin/deimos-launcher
          '';
          doInstallCheck = true;
          installCheckPhase = ''
            /usr/bin/codesign --verify --strict $out/bin/deimos-launcher
            # The default display format is human-readable DER, not a plist.
            /usr/bin/codesign --display --entitlements - --xml \
              $out/bin/deimos-launcher > entitlements.plist
            ${python}/bin/python3 -c 'import plistlib; assert plistlib.load(open("entitlements.plist", "rb")).get("com.apple.security.cs.debugger") is True'
            ${python}/bin/python3 $src/tests/check_shutdown.py $out/bin/deimos-launcher
          '';
        };

      in
      {
        packages.default = pkgs.stdenv.mkDerivation {
          pname = "deimos";
          version =
            let
              # Match only the file head: a greedy .* over all 222KB of Deimos.py overflows Nix's regex stack.
              m = builtins.match ".*tool_version: str = \"([^\"]+)\".*"
                (builtins.substring 0 8000 (builtins.readFile ./Deimos.py));
            in
            if m == null then "0.0.0" else builtins.head m;

          src = ./.;

          nativeBuildInputs = [ pkgs.makeWrapper pkgs.qt6.wrapQtAppsHook ];
          buildInputs = [ python pkgs.qt6.qtbase ];

          dontConfigure = true;
          dontBuild = true;

          installPhase = ''
            runHook preInstall

            mkdir -p $out/share/deimos
            cp -r Deimos.py src locale Deimos-logo.png $out/share/deimos/

            platformArgs=(
              ${pkgs.lib.optionalString isDarwin ''
                --prefix PYTHONPATH : "${pythonEnv}/${python.sitePackages}"
                --set PYTHONHOME "${pythonEnv}"
                --set-default QT_QPA_PLATFORM cocoa
              ''}
              ${pkgs.lib.optionalString isLinux ''
                --prefix LD_LIBRARY_PATH : ${pkgs.lib.makeLibraryPath [ pkgs.gnutls pkgs.freetype pkgs.fontconfig ]}
                --set-default QT_QPA_PLATFORM xcb
              ''}
            )
            makeWrapper ${if isDarwin then "${macosLauncher}/bin/deimos-launcher" else "${pythonEnv}/bin/python3"} \
              $out/bin/deimos \
              --add-flags "$out/share/deimos/Deimos.py" \
              --chdir "$out/share/deimos" \
              --prefix PYTHONPATH : "$out/share/deimos/src/linux_backend" \
              --prefix PATH : ${pkgs.lib.makeBinPath (linuxTools ++ [ pythonEnv wizpatch ])} \
              "''${platformArgs[@]}" "''${qtWrapperArgs[@]}"

            runHook postInstall
          '';

          meta = with pkgs.lib; {
            description = "Wizard101 automation tool";
            homepage = "https://github.com/Deimos-Wizard101/Deimos-Wizard101";
            license = licenses.gpl3Only;
            platforms = flake-utils.lib.defaultSystems;
            mainProgram = "deimos";
          };
        };

        devShells.default = pkgs.mkShell {
          inputsFrom = [ self.packages.${system}.default ];
          packages = [ pythonEnv pkgs.cargo pkgs.rustc ] ++ linuxTools;
          QT_QPA_PLATFORM = if isDarwin then "cocoa" else "xcb";
        };

        devShells.macos-bundle = pkgs.mkShell {
          packages = [ (python.withPackages (_: pythonDeps ++ [ py.pyinstaller ])) ];
          QT_QPA_PLATFORM = "cocoa";
        };
      });
}
