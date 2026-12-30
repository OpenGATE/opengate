/* --------------------------------------------------
   Copyright (C): OpenGATE Collaboration
   This software is distributed under the terms
   of the GNU Lesser General  Public Licence (LGPL)
   See LICENSE.md for further details
   -------------------------------------------------- */

#include "GateVolumeVoxelizer.h"
#if defined(_MSC_VER)
#pragma warning(push)
#pragma warning(disable : 4244 4267)
#endif
#include "GateHelpers.h"
#include "indicators.hpp"
#if defined(_MSC_VER)
#pragma warning(pop)
#endif
#include <G4GeometryWorkspace.hh>
#include <G4Navigator.hh>
#include <G4PhysicalVolumeStore.hh>
#include <G4SolidsWorkspace.hh>
#include <G4Threading.hh>
#include <itkImageRegionIteratorWithIndex.h>

#include <algorithm>
#include <chrono>
#include <future>
#include <memory>
#include <vector>

GateVolumeVoxelizer::GateVolumeVoxelizer() { fImage = ImageType::New(); }

void GateVolumeVoxelizer::Voxelize(int numberOfThreads) {
  if (numberOfThreads > 1) {
    VoxelizeMT(numberOfThreads);
    return;
  }

  // get navigator for world
  auto pvs = G4PhysicalVolumeStore::GetInstance();
  auto world = pvs->GetVolume("world");
  auto nav = std::make_unique<G4Navigator>();
  nav->SetWorldVolume(world);

  // init to loop the image
  fImage->FillBuffer(0);
  auto index = ImageType::IndexType();
  auto point = ImageType::PointType();

  // init labels
  fLabels.clear();
  fLabels["world"] = 0;

  // progress bar
  using namespace indicators;
  int interval = 1000;
  auto n = fImage->GetLargestPossibleRegion().GetNumberOfPixels() / interval;
  ProgressBar bar{option::BarWidth{50},
                  option::Start{""},
                  option::Fill{GateProgressBarFill},
                  option::Lead{GateProgressBarFill},
                  option::End{""},
                  option::ShowElapsedTime{true},
                  option::ShowRemainingTime{true},
                  option::MaxProgress{n}};

  // Find isocenter
  fIndexIsoCenter = GateVolumeVoxelizer::ContinuousIndexType();
  point.Fill(0);
  (void)fImage->TransformPhysicalPointToContinuousIndex(point, fIndexIsoCenter);

  // main loop
  using IteratorType = itk::ImageRegionIteratorWithIndex<ImageType>;
  IteratorType outputIt(fImage, fImage->GetRequestedRegion());
  outputIt.GoToBegin();
  int i = 0;
  indicators::show_console_cursor(false);
  while (!outputIt.IsAtEnd()) {
    index = outputIt.GetIndex();
    fImage->TransformIndexToPhysicalPoint(index, point);
    G4ThreeVector p = {point[0], point[1], point[2]};
    auto phys = nav->LocateGlobalPointAndSetup(p);
    if (phys != nullptr) {
      auto name = phys->GetName();
      if (fLabels.count(name) == 0) {
        fLabels[name] = fLabels.size();
      }
      ImageType::PixelType l = fLabels[name];
      outputIt.Set(l);
    }
    ++outputIt;
    ++i;
    if (i == interval) {
      bar.tick(); // very slow if too often
      i = 0;
    }
  }
  indicators::show_console_cursor(true);
}

using Iterator =
    itk::ImageRegionIteratorWithIndex<GateVolumeVoxelizer::ImageType>;

void GateVolumeVoxelizer::TraverseParallel(ParallelContext &context,
                                           indicators::ProgressBar &bar,
                                           int workers) {
  const auto region = fImage->GetRequestedRegion();
  const auto count = region.GetNumberOfPixels();
  const auto baseOffset = fImage->ComputeOffset(region.GetIndex());
  const auto worker = [&](int id) {
    G4Threading::G4SetThreadId(id);
    auto *geometry = G4GeometryWorkspace::GetPool();
    auto *solids = G4SolidsWorkspace::GetPool();
    geometry->CreateAndUseWorkspace();
    solids->CreateAndUseWorkspace();
    G4Navigator navigator;
    {
      // GetVolume can rebuild the shared lookup map if it is stale.
      std::lock_guard<std::mutex> lock(context.mutex);
      navigator.SetWorldVolume(
          G4PhysicalVolumeStore::GetInstance()->GetVolume("world"));
    }
    std::map<std::string, Label> labels{{"world", 0}};
    Iterator output(fImage, region);
    ImageType::PointType point;

    while (true) {
      const auto start =
          context.nextOffset.fetch_add(chunkSize, std::memory_order_relaxed);
      if (start >= count)
        break;
      output.SetIndex(fImage->ComputeIndex(baseOffset + start));
      const auto length = std::min(chunkSize, count - start);
      for (std::size_t i = 0; i < length; ++i, ++output) {
        fImage->TransformIndexToPhysicalPoint(output.GetIndex(), point);
        auto *phys = navigator.LocateGlobalPointAndSetup(
            {point[0], point[1], point[2]}, nullptr, i != 0);
        if (phys != nullptr) {
          const auto &name = phys->GetName();
          auto [it, inserted] = labels.try_emplace(name, 0);
          if (inserted) {
            // Only the first encounter per worker needs the shared label table.
            std::lock_guard<std::mutex> lock(context.mutex);
            const auto global = fLabels.try_emplace(name, fLabels.size());
            it->second = global.first->second;
          }
          output.Set(it->second);
        }
      }
    }
    solids->CleanUpAndDestroyAllWorkspaces();
    geometry->CleanUpAndDestroyAllWorkspaces();
  };

  std::vector<std::future<void>> tasks;
  tasks.reserve(workers);
  for (int id = 0; id < workers; ++id)
    tasks.push_back(std::async(std::launch::async, worker, id));
  // Claimed chunks can still be in flight. Reserve 100% for successful
  // completion.
  const auto limit = count - std::max<std::size_t>(1, count / 100);
  for (auto &task : tasks) {
    while (task.wait_for(std::chrono::milliseconds(100)) ==
           std::future_status::timeout) {
      const auto claimed = context.nextOffset.load(std::memory_order_relaxed);
      bar.set_progress(std::min(claimed, limit));
    }
    task.get();
  }
  bar.set_progress(count);
}

void GateVolumeVoxelizer::VoxelizeMT(int numberOfThreads) {
  fImage->FillBuffer(0);
  fLabels = {{"world", 0}};
  ImageType::PointType origin;
  origin.Fill(0);
  (void)fImage->TransformPhysicalPointToContinuousIndex(origin,
                                                        fIndexIsoCenter);

  const auto region = fImage->GetRequestedRegion();
  const auto count = region.GetNumberOfPixels();
  if (count == 0)
    return;

  using namespace indicators;
  ProgressBar bar{option::BarWidth{50},
                  option::Start{""},
                  option::Fill{GateProgressBarFill},
                  option::Lead{GateProgressBarFill},
                  option::ShowPercentage{true},
                  option::ShowElapsedTime{true},
                  option::ShowRemainingTime{true},
                  option::MaxProgress{count}};
  ParallelContext context;
  const auto chunks = 1 + (count - 1) / chunkSize;
  const int workers = std::min<std::size_t>(numberOfThreads, chunks);
  TraverseParallel(context, bar, workers);
}
