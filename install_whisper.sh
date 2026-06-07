#!/bin/bash

# Script to install whisper-cpp-python with CMake workaround
# Usage: ./install_whisper.sh

set -e

echo "Installing whisper-cpp-python with CMake workaround..."

# Activate conda environment if it exists
if [ -f ".conda/bin/activate" ]; then
    source .conda/bin/activate
    echo "✓ Conda environment activated"
else
    echo "⚠ Conda environment not found, using system Python"
fi

# Install whisper-cpp-python with CMake policy workaround
CMAKE_POLICY_VERSION_MINIMUM=3.5 pip install whisper-cpp-python==0.2.0

echo "✓ whisper-cpp-python installed successfully"