// SPDX-License-Identifier: GPL-2.0-or-later
//
// Standalone C++17 14-bit Nikon HE (TicoRAW / Compression=34713) NEF decoder CLI.
// Zero third-party dependencies: links only against nikon-he-public/*.cpp.
//
// Contract for tools/audit_media_c103.py --nef-decoder-exe:
//   Usage: he_nef_decode_cli <INPUT.NEF> <OUTPUT.u16le>
//   - Reads classic TIFF/NEF (II or MM), locates the full-resolution 14-bit RAW
//     IFD with Compression=34713 (0x8799), extracts the HE strip payload,
//     validates the JPEG-XS/TicoRAW picture header, and invokes
//     nikon_he::decode_nikon_he_image() with nikon_he::iqx_iqp_lut().
//   - Applies TIFF ActiveArea (tag 50829, [top, left, bottom, right]) when
//     present, verifies all active samples lie in [0, 16383] (14-bit), and
//     writes a headerless little-endian uint16_t Bayer raster of exactly
//     2 * active_width * active_height bytes to <OUTPUT.u16le>.
//   - Returns 0 on success; non-zero with a diagnostic on stderr on failure.

#include "nikon_he_decode.h"
#include "nikon_he_iqx_iqp_lut_data.h"
#include "nikon_he_picture_header.h"

#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <limits>
#include <set>
#include <string>
#include <utility>
#include <vector>

namespace {

constexpr uint16_t kTagNewSubfileType = 254;
constexpr uint16_t kTagImageWidth = 256;
constexpr uint16_t kTagImageLength = 257;
constexpr uint16_t kTagBitsPerSample = 258;
constexpr uint16_t kTagCompression = 259;
constexpr uint16_t kTagPhotometric = 262;
constexpr uint16_t kTagStripOffsets = 273;
constexpr uint16_t kTagSamplesPerPixel = 277;
constexpr uint16_t kTagStripByteCounts = 279;
constexpr uint16_t kTagSubIFDs = 330;
constexpr uint16_t kTagActiveArea = 50829;

constexpr uint16_t kCompressionNikonHe = 34713;  // 0x8799
constexpr uint16_t kPhotometricCfa = 32803;
constexpr uint16_t kExpectedSampleBits = 14;
constexpr uint16_t kMaxSampleValue = (1u << kExpectedSampleBits) - 1u;  // 16383
constexpr size_t kMaxIfdCount = 128;

struct TiffEntry {
    uint16_t tag = 0;
    uint16_t type = 0;
    uint32_t count = 0;
    uint64_t value_offset = 0;
    uint64_t byte_size = 0;
};

struct TiffIfd {
    uint32_t offset = 0;
    std::vector<TiffEntry> entries;
    uint32_t next_ifd = 0;
};

uint32_t tiff_type_size(uint16_t type) {
    switch (type) {
        case 1: case 2: case 6: case 7: return 1;
        case 3: case 8: return 2;
        case 4: case 9: case 11: case 13: return 4;
        case 5: case 10: case 12: return 8;
        default: return 0;
    }
}

class TiffReader {
public:
    explicit TiffReader(const std::vector<uint8_t>& buf) : data_(buf) {}

    bool parse_header(uint32_t& first_ifd, std::string& err) {
        if (data_.size() < 8) {
            err = "file too small for classic TIFF header";
            return false;
        }
        if (data_[0] == 'I' && data_[1] == 'I') {
            little_endian_ = true;
        } else if (data_[0] == 'M' && data_[1] == 'M') {
            little_endian_ = false;
        } else {
            err = "invalid TIFF byte-order marker";
            return false;
        }
        if (read_u16(2) != 42) {
            err = "unsupported TIFF magic (expected 42)";
            return false;
        }
        first_ifd = read_u32(4);
        if (first_ifd < 8 || first_ifd >= data_.size()) {
            err = "invalid IFD0 offset";
            return false;
        }
        return true;
    }

    bool collect_image_ifds(uint32_t root_offset,
                            std::vector<TiffIfd>& out_ifds,
                            std::string& err) {
        std::set<uint32_t> visited;
        std::set<uint32_t> active;
        return visit_ifd(root_offset, visited, active, out_ifds, err);
    }

    const TiffEntry* find_tag(const TiffIfd& ifd, uint16_t tag) const {
        for (const auto& e : ifd.entries) {
            if (e.tag == tag) return &e;
        }
        return nullptr;
    }

    bool read_ints(const TiffIfd& ifd,
                   uint16_t tag,
                   std::vector<uint32_t>& out,
                   std::string& err) const {
        out.clear();
        const TiffEntry* e = find_tag(ifd, tag);
        if (!e) return true;
        if (e->count == 0 || e->count > 65536) {
            err = "invalid TIFF integer tag count";
            return false;
        }
        if (e->type != 1 && e->type != 3 && e->type != 4 && e->type != 13) {
            err = "non-integer TIFF tag type";
            return false;
        }
        const uint32_t elem_size = tiff_type_size(e->type);
        if (!check_range(e->value_offset, static_cast<uint64_t>(e->count) * elem_size)) {
            err = "TIFF tag value out of bounds";
            return false;
        }
        out.reserve(e->count);
        for (uint32_t i = 0; i < e->count; ++i) {
            const size_t pos = static_cast<size_t>(e->value_offset + static_cast<uint64_t>(i) * elem_size);
            if (elem_size == 1) {
                out.push_back(data_[pos]);
            } else if (elem_size == 2) {
                out.push_back(read_u16(pos));
            } else {
                out.push_back(read_u32(pos));
            }
        }
        return true;
    }

    bool read_scalar(const TiffIfd& ifd,
                     uint16_t tag,
                     uint32_t default_value,
                     uint32_t& out,
                     std::string& err) const {
        std::vector<uint32_t> vals;
        if (!read_ints(ifd, tag, vals, err)) return false;
        if (vals.empty()) {
            out = default_value;
            return true;
        }
        if (vals.size() != 1) {
            err = "expected scalar TIFF tag";
            return false;
        }
        out = vals[0];
        return true;
    }

    bool check_range(uint64_t offset, uint64_t size) const {
        if (size == 0) return false;
        if (offset > data_.size()) return false;
        return size <= data_.size() - offset;
    }

private:
    uint16_t read_u16(size_t pos) const {
        if (little_endian_) {
            return static_cast<uint16_t>(data_[pos]) |
                   (static_cast<uint16_t>(data_[pos + 1]) << 8);
        }
        return (static_cast<uint16_t>(data_[pos]) << 8) |
               static_cast<uint16_t>(data_[pos + 1]);
    }

    uint32_t read_u32(size_t pos) const {
        if (little_endian_) {
            return static_cast<uint32_t>(data_[pos]) |
                   (static_cast<uint32_t>(data_[pos + 1]) << 8) |
                   (static_cast<uint32_t>(data_[pos + 2]) << 16) |
                   (static_cast<uint32_t>(data_[pos + 3]) << 24);
        }
        return (static_cast<uint32_t>(data_[pos]) << 24) |
               (static_cast<uint32_t>(data_[pos + 1]) << 16) |
               (static_cast<uint32_t>(data_[pos + 2]) << 8) |
               static_cast<uint32_t>(data_[pos + 3]);
    }

    bool parse_ifd(uint32_t offset, TiffIfd& out, std::string& err) const {
        if (offset < 8 || !check_range(offset, 2)) {
            err = "IFD offset out of bounds";
            return false;
        }
        const uint16_t entry_count = read_u16(offset);
        const uint64_t table_bytes = 2ull + 12ull * entry_count + 4ull;
        if (!check_range(offset, table_bytes)) {
            err = "IFD entry table extends beyond EOF";
            return false;
        }
        out.offset = offset;
        out.entries.clear();
        out.entries.reserve(entry_count);
        for (uint16_t i = 0; i < entry_count; ++i) {
            const size_t pos = static_cast<size_t>(offset) + 2u + static_cast<size_t>(i) * 12u;
            TiffEntry e;
            e.tag = read_u16(pos);
            e.type = read_u16(pos + 2);
            e.count = read_u32(pos + 4);
            const uint32_t elem_size = tiff_type_size(e.type);
            if (elem_size == 0 || e.count == 0) {
                err = "invalid TIFF tag type or zero count";
                return false;
            }
            e.byte_size = static_cast<uint64_t>(elem_size) * e.count;
            if (e.byte_size <= 4) {
                e.value_offset = pos + 8;
            } else {
                e.value_offset = read_u32(pos + 8);
                if (e.value_offset < 8 || !check_range(e.value_offset, e.byte_size)) {
                    err = "TIFF tag external data out of bounds";
                    return false;
                }
            }
            out.entries.push_back(e);
        }
        out.next_ifd = read_u32(static_cast<size_t>(offset) + 2u + static_cast<size_t>(entry_count) * 12u);
        return true;
    }

    bool visit_ifd(uint32_t offset,
                   std::set<uint32_t>& visited,
                   std::set<uint32_t>& active,
                   std::vector<TiffIfd>& out_ifds,
                   std::string& err) {
        if (active.count(offset)) {
            err = "cyclic TIFF IFD reference";
            return false;
        }
        if (visited.count(offset)) return true;
        if (out_ifds.size() >= kMaxIfdCount) {
            err = "too many TIFF IFDs";
            return false;
        }
        active.insert(offset);
        visited.insert(offset);

        TiffIfd ifd;
        if (!parse_ifd(offset, ifd, err)) return false;

        std::vector<uint32_t> subifds;
        if (!read_ints(ifd, kTagSubIFDs, subifds, err)) return false;

        const uint32_t next_ifd = ifd.next_ifd;
        out_ifds.push_back(std::move(ifd));

        for (uint32_t child : subifds) {
            if (!visit_ifd(child, visited, active, out_ifds, err)) return false;
        }
        if (next_ifd != 0) {
            if (!visit_ifd(next_ifd, visited, active, out_ifds, err)) return false;
        }
        active.erase(offset);
        return true;
    }

    const std::vector<uint8_t>& data_;
    bool little_endian_ = true;
};

struct HeRawDescriptor {
    uint32_t raw_width = 0;
    uint32_t raw_height = 0;
    uint32_t active_top = 0;
    uint32_t active_left = 0;
    uint32_t active_bottom = 0;
    uint32_t active_right = 0;
    std::vector<std::pair<uint32_t, uint32_t>> strips;
};

bool locate_he_raw_ifd(const TiffReader& reader,
                       const std::vector<TiffIfd>& ifds,
                       HeRawDescriptor& out,
                       std::string& err) {
    bool found = false;
    for (const auto& ifd : ifds) {
        uint32_t subfile_type = 0;
        uint32_t compression = 1;
        uint32_t photo = 0;
        uint32_t spp = 1;
        std::vector<uint32_t> bps;
        if (!reader.read_scalar(ifd, kTagNewSubfileType, 0, subfile_type, err)) return false;
        if (!reader.read_scalar(ifd, kTagCompression, 1, compression, err)) return false;
        if (!reader.read_scalar(ifd, kTagPhotometric, 0, photo, err)) return false;
        if (!reader.read_scalar(ifd, kTagSamplesPerPixel, 1, spp, err)) return false;
        if (!reader.read_ints(ifd, kTagBitsPerSample, bps, err)) return false;

        const bool is_raw = (subfile_type == 0) &&
                            (photo == kPhotometricCfa ||
                             (bps.size() == 1 && bps[0] == kExpectedSampleBits && spp == 1));
        if (!is_raw) continue;
        if (compression != kCompressionNikonHe) {
            err = "RAW IFD is not Nikon HE (expected Compression=34713)";
            return false;
        }
        if (found) {
            err = "multiple full-resolution HE RAW IFDs found";
            return false;
        }
        if (bps.size() != 1 || bps[0] != kExpectedSampleBits || spp != 1) {
            err = "expected 14-bit single-sample RAW IFD";
            return false;
        }

        uint32_t w = 0, h = 0;
        if (!reader.read_scalar(ifd, kTagImageWidth, 0, w, err)) return false;
        if (!reader.read_scalar(ifd, kTagImageLength, 0, h, err)) return false;
        if (w == 0 || h == 0 || (w & 1u) != 0 || (h & 1u) != 0) {
            err = "invalid even RAW dimensions";
            return false;
        }

        std::vector<uint32_t> active;
        if (!reader.read_ints(ifd, kTagActiveArea, active, err)) return false;
        uint32_t top = 0, left = 0, bottom = h, right = w;
        if (!active.empty()) {
            if (active.size() != 4) {
                err = "invalid RAW ActiveArea tag length";
                return false;
            }
            top = active[0];
            left = active[1];
            bottom = active[2];
            right = active[3];
            if (!(top < bottom && bottom <= h && left < right && right <= w)) {
                err = "RAW ActiveArea lies outside raster";
                return false;
            }
        }

        std::vector<uint32_t> offsets, counts;
        if (!reader.read_ints(ifd, kTagStripOffsets, offsets, err)) return false;
        if (!reader.read_ints(ifd, kTagStripByteCounts, counts, err)) return false;
        if (offsets.empty() || offsets.size() != counts.size()) {
            err = "missing or unpaired RAW StripOffsets/StripByteCounts";
            return false;
        }
        std::vector<std::pair<uint32_t, uint32_t>> strips;
        strips.reserve(offsets.size());
        for (size_t i = 0; i < offsets.size(); ++i) {
            if (!reader.check_range(offsets[i], counts[i])) {
                err = "RAW strip range outside file";
                return false;
            }
            strips.emplace_back(offsets[i], counts[i]);
        }

        out.raw_width = w;
        out.raw_height = h;
        out.active_top = top;
        out.active_left = left;
        out.active_bottom = bottom;
        out.active_right = right;
        out.strips = std::move(strips);
        found = true;
    }

    if (!found) {
        err = "no full-resolution Compression=34713 HE RAW IFD found";
        return false;
    }
    return true;
}

bool read_file_bytes(const std::string& path, std::vector<uint8_t>& out, std::string& err) {
    std::ifstream ifs(path, std::ios::binary | std::ios::ate);
    if (!ifs) {
        err = "cannot open input NEF: " + path;
        return false;
    }
    const std::streamoff sz = ifs.tellg();
    if (sz <= 0) {
        err = "input NEF is empty or unreadable";
        return false;
    }
    out.resize(static_cast<size_t>(sz));
    ifs.seekg(0, std::ios::beg);
    if (!ifs.read(reinterpret_cast<char*>(out.data()), sz)) {
        err = "failed reading input NEF bytes";
        return false;
    }
    return true;
}

bool write_active_u16le(const std::string& path,
                        const std::vector<uint16_t>& raw_bayer,
                        const HeRawDescriptor& desc,
                        std::string& err) {
    const uint32_t active_w = desc.active_right - desc.active_left;
    const uint32_t active_h = desc.active_bottom - desc.active_top;
    std::ofstream ofs(path, std::ios::binary | std::ios::trunc);
    if (!ofs) {
        err = "cannot open output u16le path: " + path;
        return false;
    }

    std::vector<uint8_t> row_buf(static_cast<size_t>(active_w) * 2u);
    for (uint32_t y = 0; y < active_h; ++y) {
        const size_t src_row = static_cast<size_t>(desc.active_top + y) * desc.raw_width + desc.active_left;
        for (uint32_t x = 0; x < active_w; ++x) {
            const uint16_t sample = raw_bayer[src_row + x];
            if (sample > kMaxSampleValue) {
                err = "decoded sample exceeds 14-bit range (0..16383)";
                return false;
            }
            row_buf[2u * x] = static_cast<uint8_t>(sample & 0xFFu);
            row_buf[2u * x + 1u] = static_cast<uint8_t>((sample >> 8) & 0xFFu);
        }
        ofs.write(reinterpret_cast<const char*>(row_buf.data()),
                  static_cast<std::streamsize>(row_buf.size()));
        if (!ofs) {
            err = "failed writing output u16le raster";
            return false;
        }
    }
    ofs.flush();
    if (!ofs) {
        err = "failed flushing output u16le raster";
        return false;
    }
    return true;
}

void print_usage(std::ostream& os, const char* prog) {
    os << "Usage: " << prog << " <INPUT.NEF> <OUTPUT.u16le>\n"
       << "Decode a 14-bit Nikon HE (Compression=34713) NEF into a headerless\n"
       << "little-endian uint16 active Bayer raster for audit_media_c103.py.\n";
}

}  // namespace

int main(int argc, char** argv) {
    if (argc == 2 && (std::strcmp(argv[1], "-h") == 0 || std::strcmp(argv[1], "--help") == 0)) {
        print_usage(std::cout, argv[0]);
        return 0;
    }
    if (argc != 3) {
        print_usage(std::cerr, argv[0]);
        return 2;
    }

    std::string err;
    std::vector<uint8_t> nef_bytes;
    if (!read_file_bytes(argv[1], nef_bytes, err)) {
        std::cerr << "he_nef_decode_cli: " << err << "\n";
        return 1;
    }

    TiffReader reader(nef_bytes);
    uint32_t first_ifd = 0;
    if (!reader.parse_header(first_ifd, err)) {
        std::cerr << "he_nef_decode_cli: " << err << "\n";
        return 1;
    }

    std::vector<TiffIfd> ifds;
    if (!reader.collect_image_ifds(first_ifd, ifds, err)) {
        std::cerr << "he_nef_decode_cli: " << err << "\n";
        return 1;
    }

    HeRawDescriptor desc;
    if (!locate_he_raw_ifd(reader, ifds, desc, err)) {
        std::cerr << "he_nef_decode_cli: " << err << "\n";
        return 1;
    }

    const uint8_t* strip_ptr = nullptr;
    size_t strip_size = 0;
    std::vector<uint8_t> assembled_strip;
    if (desc.strips.size() == 1) {
        strip_ptr = nef_bytes.data() + desc.strips[0].first;
        strip_size = desc.strips[0].second;
    } else {
        size_t total = 0;
        for (const auto& seg : desc.strips) total += seg.second;
        assembled_strip.reserve(total);
        for (const auto& seg : desc.strips) {
            assembled_strip.insert(assembled_strip.end(),
                                   nef_bytes.begin() + seg.first,
                                   nef_bytes.begin() + seg.first + seg.second);
        }
        strip_ptr = assembled_strip.data();
        strip_size = assembled_strip.size();
    }

    nikon_he::PictureHeader ph{};
    if (!nikon_he::parse_picture_header(strip_ptr, strip_size, ph) ||
        !nikon_he::is_supported_picture_header(ph, strip_size)) {
        std::cerr << "he_nef_decode_cli: unsupported or invalid Nikon HE picture header\n";
        return 1;
    }
    if (ph.precinct_offset >= strip_size) {
        std::cerr << "he_nef_decode_cli: precinct_offset exceeds HE strip size\n";
        return 1;
    }
    if (ph.hdr_width != desc.raw_width || ph.hdr_height != desc.raw_height) {
        std::cerr << "he_nef_decode_cli: picture header dimensions ("
                  << ph.hdr_width << "x" << ph.hdr_height
                  << ") differ from TIFF RAW IFD ("
                  << desc.raw_width << "x" << desc.raw_height << ")\n";
        return 1;
    }

    const uint64_t total_pixels = static_cast<uint64_t>(desc.raw_width) * desc.raw_height;
    if (total_pixels == 0 || total_pixels > static_cast<uint64_t>(std::numeric_limits<size_t>::max() / 2)) {
        std::cerr << "he_nef_decode_cli: RAW dimensions overflow buffer allocation\n";
        return 1;
    }
    std::vector<uint16_t> raw_bayer(static_cast<size_t>(total_pixels), 0);

    const int32_t* lut = nikon_he::iqx_iqp_lut();
    const nikon_he::HeDecodeResult res = nikon_he::decode_nikon_he_image(
        strip_ptr + ph.precinct_offset,
        strip_size - ph.precinct_offset,
        static_cast<int>(desc.raw_width),
        static_cast<int>(desc.raw_height),
        lut,
        raw_bayer.data());
    if (!res.success) {
        std::cerr << "he_nef_decode_cli: nikon_he::decode_nikon_he_image failed "
                  << "(tiles=" << res.tiles_decoded
                  << ", precincts=" << res.total_precincts << ")\n";
        return 1;
    }

    if (!write_active_u16le(argv[2], raw_bayer, desc, err)) {
        std::cerr << "he_nef_decode_cli: " << err << "\n";
        return 1;
    }

    return 0;
}
