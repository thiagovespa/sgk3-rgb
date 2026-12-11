Name:           sgk3-rgb
Version:        @VERSION@
Release:        1%{?dist}
Summary:        Sharkoon SKILLER MECH SGK3 keyboard configuration

License:        MIT
URL:            https://github.com/thiagovespa/sgk3-rgb
Source0:        %{url}/archive/refs/tags/v%{version}/%{name}-%{version}.tar.gz

BuildArch:      noarch
BuildRequires:  python3-devel
BuildRequires:  systemd-rpm-macros
BuildRequires:  desktop-file-utils
Requires:       python3 >= 3.10
# The graphical interface (sgk3-gui) needs these; the sgk3 command does not.
Recommends:     python3-gobject
Recommends:     gtk4
Recommends:     libadwaita >= 1.5

%description
Lighting effects, per-key colours, macros, key remapping and a gamer profile
for the Sharkoon SKILLER MECH SGK3 (USB 0c45:8513), stored in the keyboard
itself. Includes the sgk3 command-line tool, the sgk3-gui GTK 4 interface and
a udev rule that gives the logged-in user access to the keyboard's
configuration interface only.

%prep
%autosetup

%build

%install
install -Dm644 sgk3.py     %{buildroot}%{python3_sitelib}/sgk3.py
install -Dm644 sgk3_gui.py %{buildroot}%{python3_sitelib}/sgk3_gui.py
mkdir -p %{buildroot}%{_bindir}
printf '#!%{python3}\nimport sys\nfrom sgk3 import main\nsys.exit(main())\n' > %{buildroot}%{_bindir}/sgk3
printf '#!%{python3}\nimport sys\nfrom sgk3_gui import main\nsys.exit(main())\n' > %{buildroot}%{_bindir}/sgk3-gui
chmod 755 %{buildroot}%{_bindir}/sgk3 %{buildroot}%{_bindir}/sgk3-gui
install -Dm644 70-sgk3.rules %{buildroot}%{_udevrulesdir}/70-sgk3.rules
desktop-file-install --dir=%{buildroot}%{_datadir}/applications \
    data/io.github.thiagovespa.sgk3.desktop

%post
%udev_rules_update

%postun
%udev_rules_update

%files
%license LICENSE
%doc README.md PROTOCOL.md
%{_bindir}/sgk3
%{_bindir}/sgk3-gui
%pycached %{python3_sitelib}/sgk3.py
%pycached %{python3_sitelib}/sgk3_gui.py
%{_udevrulesdir}/70-sgk3.rules
%{_datadir}/applications/io.github.thiagovespa.sgk3.desktop
