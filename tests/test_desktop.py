import struct

import pytest

from bandlizer.app import build_parser
from bandlizer.desktop import pack_ico


def test_pack_ico_valid_header_and_entries():
    fake_16 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 10
    fake_256 = b"\x89PNG\r\n\x1a\n" + b"\x01" * 20
    raw = pack_ico([(16, fake_16), (256, fake_256)])
    reserved, ico_type, count = struct.unpack_from("<HHH", raw, 0)
    assert (reserved, ico_type, count) == (0, 1, 2)
    w1, h1, _, _, _, bpp1, size1, off1 = struct.unpack_from("<BBBBHHII", raw, 6)
    w2, h2, _, _, _, bpp2, size2, off2 = struct.unpack_from("<BBBBHHII", raw, 22)
    assert (w1, h1, bpp1, size1) == (16, 16, 32, len(fake_16))
    assert (w2, h2, bpp2, size2) == (0, 0, 32, len(fake_256))  # 256 encoded as 0 in ICO
    assert raw[off1 : off1 + size1] == fake_16
    assert raw[off2 : off2 + size2] == fake_256


def test_cli_parser_flags():
    p = build_parser()
    args = p.parse_args(["--install-desktop", "--desktop-shortcut"])
    assert args.install_desktop and args.desktop_shortcut and not args.uninstall_desktop

    args2 = p.parse_args(["--bandle", "https://open.spotify.com/playlist/xyz", "-m", "htdemucs_6s", "-d", "cpu"])
    assert args2.bandle == "https://open.spotify.com/playlist/xyz"
    assert args2.model == "htdemucs_6s"
    assert args2.device == "cpu"

    with pytest.raises(SystemExit) as exc:
        p.parse_args(["--help"])
    assert exc.value.code == 0
