# edge-vs-cost C++ execution engine -> shared library loaded by src/edge_vs_cost/engine.py
#
#   make            build the library: build/evcengine.dll (Windows), build/libevcengine.dylib
#                   (macOS), build/libevcengine.so (Linux and other POSIX)
#   make clean
#
# Windows: needs GNU make run from a POSIX shell (Git Bash) and MSVC Build Tools; the recipe
# loads vcvars64.bat itself. Override VCVARS if Visual Studio lives elsewhere. Without make,
# run cpp/build.bat from cmd or PowerShell instead (same compiler flags).
# Linux: needs g++ or clang++ (CXX). macOS: needs Xcode command line tools (clang++).
# src/edge_vs_cost/engine.py also honours $EVC_ENGINE_LIB to point at a library built elsewhere.

SRC := engine.cpp
HDR := engine.h
BUILD := build

ifeq ($(OS),Windows_NT)
VCVARS ?= C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat
LIB := $(BUILD)/evcengine.dll

# Commands are piped into cmd: passing quoted paths as cmd arguments from MSYS gets mangled.
$(LIB): $(SRC) $(HDR) | $(BUILD)
	printf '%s\r\n' '@call "$(VCVARS)" >nul' \
	  '@cl /nologo /O2 /std:c++17 /EHsc /fp:precise /LD $(SRC) /Fo$(BUILD)\ /Fe$(BUILD)\evcengine.dll' \
	  '@exit %ERRORLEVEL%' | cmd //q
else
UNAME_S := $(shell uname -s)
ifeq ($(UNAME_S),Darwin)
CXXFLAGS ?= -O2 -std=c++17 -fPIC
LIB := $(BUILD)/libevcengine.dylib
SHARED := -dynamiclib
else
CXXFLAGS ?= -O2 -std=c++17 -fPIC -pthread
LIB := $(BUILD)/libevcengine.so
SHARED := -shared
endif

$(LIB): $(SRC) $(HDR) | $(BUILD)
	$(CXX) $(CXXFLAGS) $(SHARED) -o $@ $(SRC)
endif

.PHONY: all clean
.DEFAULT_GOAL := all
all: $(LIB)

$(BUILD):
	mkdir -p $(BUILD)

clean:
	rm -rf $(BUILD)
