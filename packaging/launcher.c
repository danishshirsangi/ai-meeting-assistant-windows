// Run the adjacent embedded interpreter without relying on PATH or a console.
#define UNICODE
#include <windows.h>
#include <wchar.h>

int WINAPI WinMain(HINSTANCE instance, HINSTANCE prev, LPSTR args, int show) {
    static WCHAR path[32768];
    DWORD n = GetModuleFileNameW(NULL, path, 32768);
    if (n && n < 32740 && wcsrchr(path, L'\\')) {
        *wcsrchr(path, L'\\') = 0;
        if (SetCurrentDirectoryW(path)) {
            wcscat(path, L"\\python312.dll");
            HMODULE python = LoadLibraryExW(path, NULL, LOAD_WITH_ALTERED_SEARCH_PATH);
            if (python) {
                typedef int (__cdecl *PythonMain)(int, wchar_t **);
                PythonMain run = (PythonMain)GetProcAddress(python, "Py_Main");
                wchar_t *argv[] = {L"AI-Meeting-Assistant.exe", L"-B", L"main.py", NULL};
                if (run && GetFileAttributesW(L"main.py") != INVALID_FILE_ATTRIBUTES)
                    return run(3, argv);
            }
        }
    }
    MessageBoxW(NULL, L"Extract the complete portable ZIP to a writable folder first.",
                L"AI Meeting Assistant", MB_ICONERROR);
    return 1;
}
