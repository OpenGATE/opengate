/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#ifndef GateVolumeVoxelizer_h
#define GateVolumeVoxelizer_h

#include <itkImage.h>

#include <atomic>
#include <map>
#include <mutex>
#include <string>

namespace indicators {
class ProgressBar;
}

class GateVolumeVoxelizer {
public:
  GateVolumeVoxelizer();

  typedef itk::Image<unsigned char, 3> ImageType;
  typename ImageType::Pointer fImage;
  typedef itk::ContinuousIndex<float, 3> ContinuousIndexType;

  void Voxelize(int numberOfThreads = 1);

  std::map<std::string, unsigned char> fLabels;
  ContinuousIndexType fIndexIsoCenter;

private:
  using Label = ImageType::PixelType;
  static constexpr std::size_t chunkSize = 1024;

  struct ParallelContext {
    std::atomic<std::size_t> nextOffset{0};
    std::mutex mutex;
  };

  void VoxelizeMT(int numberOfThreads);
  void TraverseParallel(ParallelContext &context, indicators::ProgressBar &bar,
                        int workers);
};

#endif // GateVolumeVoxelizer_h
