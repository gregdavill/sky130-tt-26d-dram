# Standalone OpenSTA (`sta`) from the OpenROAD source in nixpkgs (src/sta), to check the
# macro Liberty file. The OpenSTA inside the darwin nixpkgs openroad rejects every
# Liberty float (std::from_chars), so stringFloat is patched to strtof.
{ pkgs }:
pkgs.stdenv.mkDerivation {
  pname = "opensta";
  version = "openroad-${pkgs.openroad.version}";
  src = pkgs.openroad.src;
  sourceRoot = "${pkgs.openroad.src.name}/src/sta";
  patches = [ ./opensta-stringfloat.patch ];
  nativeBuildInputs = with pkgs; [ cmake bison flex swig ];
  buildInputs = with pkgs; [ tcl eigen cudd zlib spdlog ];
  cmakeBuildDir = "cmake-build";   # "build" clashes with the BUILD (bazel) file on a case-insensitive fs
  cmakeFlags = [ "-DBUILD_TESTS=OFF" "-DUSE_TCL_READLINE=OFF" "-DCUDD_DIR=${pkgs.cudd}"
                 "-DTCL_LIBRARY=${pkgs.tcl}/lib/libtcl${pkgs.tcl.release}${pkgs.stdenv.hostPlatform.extensions.sharedLibrary}"
                 "-DTCL_HEADER=${pkgs.tcl}/include/tcl.h" ];
}
