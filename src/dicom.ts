import { constants, DicomImage, NativePixelDecoder } from "dcmjs-imaging";
import codecsUrl from "dcmjs-imaging/build/dcmjs-native-codecs.wasm?url";

const { TransferSyntax } = constants;
const nativePixelSyntaxes = new Set([
  TransferSyntax.ImplicitVRLittleEndian,
  TransferSyntax.ExplicitVRLittleEndian,
  TransferSyntax.ExplicitVRBigEndian,
  TransferSyntax.DeflatedExplicitVRLittleEndian,
]);

export async function openDicom(file: File) {
  const image = new DicomImage(await file.arrayBuffer());
  if (!nativePixelSyntaxes.has(image.getTransferSyntaxUid()) && !NativePixelDecoder.isInitialized()) {
    await NativePixelDecoder.initializeAsync({ webAssemblyModulePathOrUrl: codecsUrl });
  }

  return {
    frameCount: image.getNumberOfFrames(),
    renderFrame: (index: number) => renderFrame(image, index),
  };
}

async function renderFrame(image: DicomImage, frame: number): Promise<Blob> {
  const { width, height, pixels } = image.render({ frame, renderOverlays: false });
  const canvas = new OffscreenCanvas(width, height);
  const context = canvas.getContext("2d");
  if (!context) throw new Error("Canvas 2D context unavailable");

  context.putImageData(new ImageData(new Uint8ClampedArray(pixels), width, height), 0, 0);
  return canvas.convertToBlob({ type: "image/png" });
}
