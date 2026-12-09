# 단위 테스트 (FIRMWARE-RULES.md 11절)
#   시험 대상 모듈 소스 + 시험 파일 + 가짜 함수만 묶어 모듈마다 실행 파일 하나를 만듭니다.
include(FetchContent)

# Unity 테스트 프레임워크 v2.6.1 (커밋 고정)
FetchContent_Declare(unity
	GIT_REPOSITORY https://github.com/ThrowTheSwitch/Unity.git
	GIT_TAG        cbcd08fa7de711053a3deec6339ee89cad5d2697
)
FetchContent_MakeAvailable(unity)

set(FW_ROOT ${CMAKE_CURRENT_LIST_DIR}/..)

# fw_add_test(<이름> <시험 대상 소스...>) : Test/<이름>.c 와 대상 소스로 시험 실행 파일 생성
function(fw_add_test name)
	add_executable(${name} ${name}.c ${ARGN})
	target_include_directories(${name} PRIVATE ${FW_INCLUDE_DIRS} ${CMAKE_CURRENT_LIST_DIR})
	target_link_libraries(${name} unity)
	add_test(NAME ${name} COMMAND ${name})
endfunction()

fw_add_test(test_Os ${FW_ROOT}/Bsw/Os/Os.c)
fw_add_test(test_Com ${FW_ROOT}/Bsw/Com/Com.c ${FW_ROOT}/Bsw/Com/gen/control.c)
fw_add_test(test_codec ${FW_ROOT}/Bsw/Com/gen/control.c)

# W2: 장치·안전·진단 (App은 가짜 Rte로 시험)
fw_add_test(test_IoHwAb ${FW_ROOT}/Bsw/IoHwAb/IoHwAb.c ${FW_ROOT}/Bsw/IoHwAb/Pca9685.c ${FW_ROOT}/Bsw/IoHwAb/Mpu6050.c)
fw_add_test(test_Dem ${FW_ROOT}/Bsw/Dem/Dem.c)
fw_add_test(test_Dcm ${FW_ROOT}/Bsw/Dcm/Dcm.c ${FW_ROOT}/Bsw/Dem/Dem.c)
fw_add_test(test_SafetyMgr ${FW_ROOT}/App/SafetyMgr/SafetyMgr.c fake_Rte.c)
fw_add_test(test_DriveCtrl ${FW_ROOT}/App/DriveCtrl/DriveCtrl.c fake_Rte.c)
fw_add_test(test_Monitor ${FW_ROOT}/App/Monitor/Monitor.c fake_Rte.c)
if(NOT WIN32)
	target_link_libraries(test_IoHwAb m)
endif()
